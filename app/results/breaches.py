"""Known data breaches for one email address, from the free XposedOrNot API.

Source: ``GET https://api.xposedornot.com/v1/check-email/{email}`` (no key). Its own
limits are 2 requests a second, 25 an hour and 100 a day per IP, so this module keeps
inside them on purpose:

* a per-address cache (keyed by a hash, the address itself is not kept) so the same
  address is never asked twice in a day;
* a per-session cap, lower than the source's own hourly and daily limits, and a spacing
  between requests;
* no retry, no second route, no change of identity when the source says no. A refused,
  limited or failed call is "could not check", never "no breaches".

The answer is read from the body, not the status code: a clean address comes back as
HTTP 200 with ``{"Error": "Not found", "email": null}``. Only a ``breaches`` list is a
finding. Names and dates come from the source's ``/v1/breaches`` list, cached for a day;
when it cannot be read the names are still shown and the date is left blank.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from typing import Any, Awaitable, Callable
from urllib.parse import quote

CHECK_URL = "https://api.xposedornot.com/v1/check-email/{email}"
CATALOG_URL = "https://api.xposedornot.com/v1/breaches"
USER_AGENT = "TraceOSINT/0.1 (academic research project)"
SOURCE_NAME = "XposedOrNot"

FOUND = "found"
NOT_FOUND = "not_found"
UNKNOWN = "unknown"

CACHE_SECONDS = 24 * 3600
MIN_INTERVAL = 0.6  # the source allows 2 a second; this is well under
SESSION_CAP_PER_HOUR = 20  # the source allows 25
SESSION_CAP_PER_DAY = 80  # the source allows 100

#: One GET, no redirects: (status, body). Injected so a test never touches the network.
BreachFetch = Callable[[str], Awaitable[tuple[int, str]]]

_EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$")


def is_valid_email(address: str) -> bool:
    """A well-formed address. A malformed one is refused before any request is made."""
    value = (address or "").strip()
    return len(value) <= 254 and bool(_EMAIL.match(value)) and ".." not in value


async def default_fetch(url: str) -> tuple[int, str]:
    import aiohttp

    timeout = aiohttp.ClientTimeout(total=15)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url, allow_redirects=False, headers=headers) as response:
            return response.status, await response.text()


def parse_check_body(status: int, body: str) -> tuple[str, list[str]]:
    """(state, breach names) from one check-email response, read from the body."""
    if status == 429 or status >= 500 or status in (401, 403):
        return UNKNOWN, []
    try:
        data = json.loads(body)
    except (TypeError, ValueError):
        return UNKNOWN, []
    if not isinstance(data, dict):
        return UNKNOWN, []
    breaches = data.get("breaches")
    if breaches is not None:
        names: list[str] = []
        for group in breaches if isinstance(breaches, list) else []:
            for name in group if isinstance(group, list) else [group]:
                if isinstance(name, str) and name and name not in names:
                    names.append(name)
        return (FOUND, names) if names else (UNKNOWN, [])
    error = str(data.get("Error") or data.get("error") or "").strip().lower()
    if error == "not found" and not data.get("email"):
        return NOT_FOUND, []
    return UNKNOWN, []


def parse_catalog(body: str) -> dict[str, str]:
    """Breach name -> date (YYYY-MM-DD), from the source's own breach list."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError):
        return {}
    rows = data.get("exposedBreaches") if isinstance(data, dict) else None
    out: dict[str, str] = {}
    for row in rows or []:
        if isinstance(row, dict) and row.get("breachID"):
            out[str(row["breachID"])] = str(row.get("breachedDate") or "")[:10]
    return out


class BreachChecker:
    """The cache, the cap and the spacing, in one place so every caller shares them."""

    def __init__(
        self,
        fetch: BreachFetch | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        hour_cap: int = SESSION_CAP_PER_HOUR,
        day_cap: int = SESSION_CAP_PER_DAY,
    ) -> None:
        self._fetch = fetch
        self._clock = clock
        self._sleep = sleep
        self._hour_cap = hour_cap
        self._day_cap = day_cap
        self._cache: dict[str, tuple[float, str, list[str]]] = {}
        self._catalog: tuple[float, dict[str, str]] | None = None
        self._calls: list[float] = []
        self._lock = asyncio.Lock()
        self.requests_made = 0

    def _within_cap(self) -> bool:
        now = self._clock()
        self._calls = [t for t in self._calls if now - t < 86400]
        hour = sum(1 for t in self._calls if now - t < 3600)
        return hour < self._hour_cap and len(self._calls) < self._day_cap

    async def _get(self, url: str) -> tuple[int, str] | None:
        """One counted, spaced request. ``None`` when the cap says not to ask."""
        if not self._within_cap():
            return None
        if self._calls:
            wait = MIN_INTERVAL - (self._clock() - self._calls[-1])
            if wait > 0:
                await self._sleep(wait)
        self._calls.append(self._clock())
        self.requests_made += 1
        fetch = self._fetch or default_fetch
        try:
            return await fetch(url)
        except Exception:  # noqa: BLE001 - any failure is "could not check", never retried
            return None

    async def _names_with_dates(self) -> dict[str, str]:
        now = self._clock()
        if self._catalog and now - self._catalog[0] < CACHE_SECONDS:
            return self._catalog[1]
        got = await self._get(CATALOG_URL)
        dates = parse_catalog(got[1]) if got and got[0] == 200 else {}
        if dates:
            self._catalog = (now, dates)
        return dates

    async def check(self, address: str) -> dict[str, Any]:
        """The breach block for one address, in the shape the email panel carries."""
        email = (address or "").strip().lower()
        if not is_valid_email(email):
            return self._block(UNKNOWN, [], {}, "malformed")
        key = hashlib.sha256(email.encode()).hexdigest()
        async with self._lock:
            hit = self._cache.get(key)
            if hit and self._clock() - hit[0] < CACHE_SECONDS:
                dates = await self._names_with_dates() if hit[1] == FOUND else {}
                return self._block(hit[1], hit[2], dates, "cached")
            got = await self._get(CHECK_URL.format(email=quote(email, safe="@")))
            if got is None:
                return self._block(UNKNOWN, [], {}, "unavailable")
            state, names = parse_check_body(*got)
            if state == UNKNOWN:
                return self._block(UNKNOWN, [], {}, "unclear")
            self._cache[key] = (self._clock(), state, names)
            dates = await self._names_with_dates() if state == FOUND else {}
            return self._block(state, names, dates, "live")

    @staticmethod
    def _block(state: str, names: list[str], dates: dict[str, str], origin: str) -> dict[str, Any]:
        items = [{"name": n, "date": dates.get(n, "")} for n in names]
        items.sort(key=lambda i: (i["date"] == "", i["date"]), reverse=False)
        if state == FOUND:
            detail = f"{SOURCE_NAME} lists this address in {len(items)} known breach(es)."
        elif state == NOT_FOUND:
            detail = f"{SOURCE_NAME} has no known breach for this address."
        else:
            detail = f"{SOURCE_NAME} could not be checked for this address ({origin})."
        return {
            "state": state,
            "count": len(items) if state == FOUND else None,
            "items": items,
            "source": SOURCE_NAME,
            "origin": origin,
            "detail": detail,
        }


_default: BreachChecker | None = None


def default_checker() -> BreachChecker:
    global _default
    if _default is None:
        _default = BreachChecker()
    return _default
