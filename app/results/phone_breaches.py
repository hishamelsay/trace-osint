"""Known data breaches for one phone number, from BreachDirectory on RapidAPI.

Source: ``GET https://breachdirectory.p.rapidapi.com/?func=auto&term={number}`` with the
``X-RapidAPI-Key`` and ``X-RapidAPI-Host`` headers. It is keyed, and its free plan allows
ten requests a month, so this module is deliberately stingier than the free source the
email panel uses:

* the answer for a number is cached for thirty days, keyed by a hash of the number, so a
  page that is opened twice does not spend a second request;
* a monthly cap sits one below the plan's ten, so the panel can still say "could not
  check" instead of the source refusing every remaining call;
* no retry, no second route, no change of identity when the source says no. A refused,
  limited or unreadable call is "could not check", never "no breaches".

What it shows is the names of the breaches a number appears in. The source also returns
password and hash fields; those are never read into an answer, so nothing this module
produces can carry a credential.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from typing import Any, Awaitable, Callable
from urllib.parse import quote

CHECK_URL = "https://breachdirectory.p.rapidapi.com/?func=auto&term={term}"
API_HOST = "breachdirectory.p.rapidapi.com"
SOURCE_NAME = "BreachDirectory"

FOUND = "found"
NOT_FOUND = "not_found"
UNKNOWN = "unknown"

#: The free plan allows ten requests a month. One is held back so the build can answer
#: "the allowance is used up" instead of showing the source's own refusal as a failure.
PLAN_REQUESTS_PER_MONTH = 10
MONTHLY_CAP = PLAN_REQUESTS_PER_MONTH - 1

#: A month is a long time for a breach list to be wrong, and every look costs a tenth of
#: the month's allowance: the answer for one number is kept for thirty days.
CACHE_SECONDS = 30 * 24 * 3600

#: One GET, no redirects: (status, body). Injected so a test never touches the network.
BreachFetch = Callable[[str], Awaitable[tuple[int, str]]]

_PHONE = re.compile(r"^\+[1-9][0-9]{6,14}$")

#: The reason a check produced no answer, as a catalogue key: the sentence a reader gets
#: is the page's language, so the panel carries the key and not the English words.
REASON_NEED_KEY = "phone_breach_need_key"
REASON_LIMIT = "phone_breach_limit"
REASON_KEY_REFUSED = "phone_breach_key_refused"
REASON_FAILED = "phone_breach_failed"
REASON_MALFORMED = "phone_breach_malformed"


def is_valid_number(number: str) -> bool:
    """An E.164 number. Anything else is refused before a request is made."""
    return bool(_PHONE.match((number or "").strip()))


def api_key() -> str:
    """The key this build has, or an empty string. Read at call time, not at import."""
    return os.environ.get("BREACH_API_KEY", "").strip()


async def default_fetch(url: str, key: str) -> tuple[int, str]:
    import aiohttp

    timeout = aiohttp.ClientTimeout(total=15)
    headers = {
        "X-RapidAPI-Key": key,
        "X-RapidAPI-Host": API_HOST,
        "Accept": "application/json",
    }
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url, allow_redirects=False, headers=headers) as response:
            return response.status, await response.text()


def _breach_names(payload: Any) -> list[str]:
    """The breach names in one response, deduplicated, and nothing else from it.

    The source answers with a list of records, each carrying the password and hash it
    found next to the breaches it came from. Only the breach names are read here: a
    password or a hash in a panel would be a credential on a page, and this build does
    not print one.
    """
    names: list[str] = []
    records = payload if isinstance(payload, list) else []
    for record in records:
        if not isinstance(record, dict):
            continue
        sources = record.get("sources")
        for name in sources if isinstance(sources, list) else [sources]:
            if isinstance(name, str) and name.strip() and name.strip() not in names:
                names.append(name.strip())
    return names


def parse_answer(status: int, body: str) -> dict[str, Any]:
    """What one answer means, read from the status and the body.

    A clean number comes back as a successful body with ``found`` at zero; the source's
    own limit comes back as 429. Neither is an error in this build's sense: the first is
    an answer, the second is a check that could not be made.
    """
    if status == 429:
        return {"state": UNKNOWN, "items": [], "reason_key": REASON_LIMIT}
    if status in (401, 403):
        return {"state": UNKNOWN, "items": [], "reason_key": REASON_KEY_REFUSED}
    if status != 200:
        return {"state": UNKNOWN, "items": [], "reason_key": REASON_FAILED}
    try:
        data = json.loads(body)
    except (TypeError, ValueError):
        return {"state": UNKNOWN, "items": [], "reason_key": REASON_MALFORMED}
    if not isinstance(data, dict):
        return {"state": UNKNOWN, "items": [], "reason_key": REASON_MALFORMED}
    names = _breach_names(data.get("result"))
    found = data.get("found")
    if names:
        return {"state": FOUND, "items": [{"name": name} for name in names], "reason_key": None}
    # A body that says nothing either way is not an absence. Only the source's own zero
    # is: `found` at 0 with no names.
    if isinstance(found, int) and found == 0:
        return {"state": NOT_FOUND, "items": [], "reason_key": None}
    if isinstance(found, int) and found > 0:
        # Records were reported but none of them named a breach: the answer cannot be
        # read as either found or clean, so it is neither.
        return {"state": UNKNOWN, "items": [], "reason_key": REASON_MALFORMED}
    return {"state": UNKNOWN, "items": [], "reason_key": REASON_MALFORMED}


def _cache_key(number: str) -> str:
    """A hash, so the cache holds no number in clear."""
    return hashlib.sha256(number.strip().encode("utf-8")).hexdigest()


class PhoneBreachChecker:
    """The breach answer for one number, within this build's allowance."""

    def __init__(
        self,
        *,
        fetch: BreachFetch | None = None,
        key: Callable[[], str] = api_key,
        now: Callable[[], float] = time.time,
        cache_seconds: int = CACHE_SECONDS,
        monthly_cap: int = MONTHLY_CAP,
    ) -> None:
        self._fetch = fetch or default_fetch
        self._key = key
        self._now = now
        self._cache_seconds = cache_seconds
        self._monthly_cap = monthly_cap
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._month = ""
        self._spent = 0

    # -- the allowance ---------------------------------------------------------
    def _spend(self) -> bool:
        """Take one request from this month's allowance, or refuse."""
        month = time.strftime("%Y-%m", time.gmtime(self._now()))
        if month != self._month:
            self._month, self._spent = month, 0
        if self._spent >= self._monthly_cap:
            return False
        self._spent += 1
        return True

    # -- the check -------------------------------------------------------------
    async def check(self, number: str) -> dict[str, Any]:
        """The breaches this number appears in, or why this build could not say."""
        key = self._key()
        if not key:
            return {
                "state": UNKNOWN,
                "items": [],
                "reason_key": REASON_NEED_KEY,
                "source": SOURCE_NAME,
            }
        value = (number or "").strip()
        if not is_valid_number(value):
            return {
                "state": UNKNOWN,
                "items": [],
                "reason_key": REASON_MALFORMED,
                "source": SOURCE_NAME,
            }
        cache_key = _cache_key(value)
        cached = self._cache.get(cache_key)
        if cached is not None and self._now() - cached[0] < self._cache_seconds:
            return dict(cached[1])
        if not self._spend():
            return {
                "state": UNKNOWN,
                "items": [],
                "reason_key": REASON_LIMIT,
                "source": SOURCE_NAME,
            }
        url = CHECK_URL.replace("{term}", quote(value, safe=""))
        try:
            status, body = await self._fetch(url, key)
        except Exception:  # noqa: BLE001 - a failed call is "could not check", never "clean"
            return {
                "state": UNKNOWN,
                "items": [],
                "reason_key": REASON_FAILED,
                "source": SOURCE_NAME,
            }
        answer = parse_answer(status, body)
        answer["source"] = SOURCE_NAME
        # Only an answer is cached. A limited or failed call is not this number's answer,
        # and keeping it would turn one refusal into thirty days of it.
        if answer["state"] in (FOUND, NOT_FOUND):
            self._cache[cache_key] = (self._now(), answer)
        return dict(answer)


_default: PhoneBreachChecker | None = None


def default_checker() -> PhoneBreachChecker:
    """The checker this process shares, so the cache and the allowance are one."""
    global _default
    if _default is None:
        _default = PhoneBreachChecker()
    return _default
