"""The email panel: what the address itself shows, and what the domain publishes.

Three things are reported, and each says only what it can support:

* **Mail exchangers.** The domain's MX records with their priorities, from a live DNS
  lookup. Three states, the same discipline the RDAP panel uses: ``found`` with the
  records, ``not_found`` when the domain resolves but publishes no MX, and ``unknown``
  when the lookup itself fails. A domain with no MX can still receive mail on its A
  record, so ``not_found`` here is never a statement that the address is dead.
* **Registration (RDAP).** What the registry publishes about the domain's registration,
  from the one question :mod:`app.results.domain` asks. It is folded into this panel so
  the domain's four facts sit together, and it keeps the same three states: a registry
  that could not be asked is ``unknown`` with the reason in place, never a missing row.
* **SPF and DMARC.** The two TXT-based policies that say who may send mail as the
  domain and what a receiver should do with mail that fails. Same three states, same
  reading: an absent policy is a fact about the domain's mail setup, never a verdict on
  the address or on whether it is in use.
* **Disposable domain.** A static, offline list of mail providers whose addresses are
  throwaway. No network call and no inference about a person: it is a property of the
  domain, and the list says so.
* **Role address.** Whether the local part is a functional mailbox (``admin``,
  ``postmaster``, ``noreply``) rather than a personal one. Also offline, also a stated
  property of the address.

Nothing here looks the address up anywhere, and nothing here says whether an account
exists: that is what a platform check is for, and it is reported separately.
"""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable

from app.results.domain import DISCLAIMER as RDAP_DISCLAIMER
from app.results.domain import DISCLAIMER_KEY as RDAP_DISCLAIMER_KEY
from app.results.domain import check_domain, fetch_rdap

#: Functional mailboxes: a message sent here reaches a role, not a person. The list is
#: the conventional set from RFC 2142 plus the ones providers actually use.
ROLE_LOCAL_PARTS: frozenset[str] = frozenset(
    {
        "abuse",
        "admin",
        "administrator",
        "billing",
        "contact",
        "dns",
        "donotreply",
        "ftp",
        "help",
        "hostmaster",
        "hr",
        "info",
        "jobs",
        "legal",
        "marketing",
        "no-reply",
        "noreply",
        "office",
        "postmaster",
        "press",
        "privacy",
        "root",
        "sales",
        "security",
        "support",
        "webmaster",
        "www",
    }
)

#: Domains whose published purpose is a throwaway address. Static and offline, taken
#: from the providers' own published domains on 2026-12-06. It is a list, not a
#: verdict: a domain missing from it is not a domain that keeps an address.
DISPOSABLE_DOMAINS: frozenset[str] = frozenset(
    {
        "10minutemail.com",
        "20minutemail.com",
        "dispostable.com",
        "dropmail.me",
        "emailondeck.com",
        "fakeinbox.com",
        "getairmail.com",
        "getnada.com",
        "guerrillamail.com",
        "guerrillamail.net",
        "inboxbear.com",
        "mailcatch.com",
        "maildrop.cc",
        "mailinator.com",
        "mailnesia.com",
        "mintemail.com",
        "moakt.com",
        "sharklasers.com",
        "spam4.me",
        "temp-mail.org",
        "tempail.com",
        "tempmail.com",
        "tempmailo.com",
        "throwawaymail.com",
        "trashmail.com",
        "yopmail.com",
    }
)

#: The states the MX block can be in, in the words the panel prints.
MX_FOUND = "found"
MX_NOT_FOUND = "not_found"
MX_UNKNOWN = "unknown"

#: A resolver returns the MX records for a domain, lowest priority first, and raises
#: whatever the DNS library raises. It is injected so a test never touches the network.
MxResolver = Callable[[str], Awaitable[list[tuple[int, str]]]]


async def resolve_mx(domain: str) -> list[tuple[int, str]]:
    """The domain's MX records, from the system resolver, lowest priority first."""
    import dns.asyncresolver
    import dns.resolver

    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = 5.0
    answer = await resolver.resolve(domain, "MX")
    records = [(int(record.preference), str(record.exchange).rstrip(".")) for record in answer]
    return sorted(records)


async def mx_block(domain: str, *, resolve: MxResolver = resolve_mx) -> dict[str, Any]:
    """The MX records, or the reason there are none, in one of three states."""
    import dns.exception
    import dns.resolver

    try:
        records = await resolve(domain)
    except dns.resolver.NXDOMAIN:
        return {
            "state": MX_UNKNOWN,
            "records": [],
            "detail_key": "email_mx_nxdomain",
            "detail": (
                "The domain does not resolve at all (NXDOMAIN), so no mail exchanger could "
                "be read. That is a fact about the domain name, not a verdict on the address."
            ),
        }
    except dns.resolver.NoAnswer:
        return {
            "state": MX_NOT_FOUND,
            "records": [],
            "detail_key": "email_mx_no_mx",
            "detail": (
                "The domain resolves but publishes no MX record. It can still receive mail "
                "on its A record, so this is not evidence that the address is dead."
            ),
        }
    except dns.exception.Timeout:
        return {
            "state": MX_UNKNOWN,
            "records": [],
            "detail": "The DNS lookup timed out. Nothing was learned about the domain.",
        }
    except (dns.resolver.NoNameservers, dns.exception.DNSException, OSError) as error:
        return {
            "state": MX_UNKNOWN,
            "records": [],
            "detail_key": "email_mx_failed",
            "detail_vars": {"error": type(error).__name__},
            "detail": f"The DNS lookup failed ({type(error).__name__}). Nothing was learned about the domain.",
        }
    if not records:
        return {
            "state": MX_NOT_FOUND,
            "records": [],
            "detail_key": "email_mx_no_mx",
            "detail": (
                "The domain resolves but publishes no MX record. It can still receive mail "
                "on its A record, so this is not evidence that the address is dead."
            ),
        }
    return {
        "state": MX_FOUND,
        "records": [{"priority": priority, "host": host} for priority, host in records],
        "detail_key": "email_mx_found_detail",
        "detail_vars": {"n": len(records)},
        "detail": (
            f"The domain publishes {len(records)} mail exchanger"
            f"{'' if len(records) == 1 else 's'}; mail for it is delivered to the lowest "
            "priority number first."
        ),
    }


#: The states the SPF and DMARC blocks can be in, in the words the panel prints. They
#: share the MX vocabulary on purpose: one reading, three blocks.
POLICY_FOUND = MX_FOUND
POLICY_NOT_FOUND = MX_NOT_FOUND
POLICY_UNKNOWN = MX_UNKNOWN

#: A TXT resolver returns every TXT record published at a name, each already joined into
#: one string, and raises whatever the DNS library raises. Injected, so a test never
#: touches the network.
TxtResolver = Callable[[str], Awaitable[list[str]]]


async def resolve_txt(name: str) -> list[str]:
    """Every TXT record at a name, from the system resolver."""
    import dns.asyncresolver

    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = 5.0
    answer = await resolver.resolve(name, "TXT")
    records: list[str] = []
    for record in answer:
        # dnspython hands back one string per quoted chunk; a record over 255 bytes is
        # published in several chunks and is only meaningful joined back together.
        records.append("".join(part.decode("utf-8", "replace") for part in record.strings))
    return records


def _txt_failure(error: BaseException, name: str) -> dict[str, Any] | None:
    """The block a failed TXT lookup produces, or None when the failure is an absence."""
    import dns.exception
    import dns.resolver

    if isinstance(error, dns.resolver.NXDOMAIN):
        return {
            "state": POLICY_NOT_FOUND,
            "record": "",
            "detail_key": "email_txt_nxdomain",
            "detail_vars": {"name": name},
            "detail": (
                f"'{name}' does not resolve, so nothing is published there. That is a fact "
                "about the domain name, not a verdict on the address."
            ),
        }
    if isinstance(error, dns.resolver.NoAnswer):
        return None
    if isinstance(error, dns.exception.Timeout):
        return {
            "state": POLICY_UNKNOWN,
            "record": "",
            "detail_key": "email_txt_timeout",
            "detail": "The TXT lookup timed out. Nothing was learned about the domain.",
        }
    if isinstance(error, (dns.resolver.NoNameservers, dns.exception.DNSException, OSError)):
        return {
            "state": POLICY_UNKNOWN,
            "record": "",
            "detail_key": "email_txt_failed",
            "detail_vars": {"error": type(error).__name__},
            "detail": (
                f"The TXT lookup failed ({type(error).__name__}). Nothing was learned about "
                "the domain."
            ),
        }
    return None


def _spf_records(records: list[str]) -> list[str]:
    return [record for record in records if record.lower().startswith("v=spf1")]


def _dmarc_records(records: list[str]) -> list[str]:
    return [record for record in records if record.lower().startswith("v=dmarc1")]


def _dmarc_policy(record: str) -> str:
    """The ``p=`` value of a DMARC record, or an empty string when it does not set one."""
    for tag in record.split(";"):
        key, _, value = tag.strip().partition("=")
        if key.strip().lower() == "p":
            return value.strip().lower()
    return ""


_DMARC_MEANING = {
    "none": "a receiver that sees mail failing the check is asked to report it and deliver it anyway",
    "quarantine": "a receiver that sees mail failing the check is asked to treat it as suspicious",
    "reject": "a receiver that sees mail failing the check is asked to refuse it",
}


#: (status, body) for one RDAP GET, without following redirects. Injected, so a test
#: never touches the network and a caller can point it at its own settings.
RdapFetch = Callable[[str], Awaitable[tuple[int, str]]]


async def _default_rdap_fetch(url: str) -> tuple[int, str]:
    """The project's own RDAP request: no redirects, its own User-Agent."""
    return await fetch_rdap(url, timeout=12.0, user_agent="TraceOSINT/0.1 (academic research project)")


def _rdap_facts(record: dict[str, Any] | None) -> list[dict[str, str]]:
    """The few fields of a parsed RDAP record a reader asks for first, in reading order."""
    if not record:
        return []
    facts: list[dict[str, str]] = []

    def add(label: str, value: Any) -> None:
        if value in (None, "", [], {}):
            return
        if isinstance(value, (list, tuple)):
            value = ", ".join(str(item) for item in value)
        facts.append({"label": label, "label_key": "rdap_fact_" + label.lower().replace(" ", "_"), "value": str(value)})

    add("Registry handle", record.get("handle"))
    add("Registrar", record.get("registrar"))
    dates = record.get("dates") or {}
    for key, label in (
        ("registration", "Registered"),
        ("expiration", "Expires"),
        ("last changed", "Last changed"),
    ):
        add(label, dates.get(key))
    add("Status", record.get("statuses"))
    add("Nameservers", record.get("nameservers"))
    return facts


async def rdap_block(domain: str, *, fetch: RdapFetch = _default_rdap_fetch) -> dict[str, Any]:
    """What the registry publishes about the domain's registration, or why it could not say."""
    check = await check_domain(domain, fetch=fetch)
    return {
        "state": check.state,
        "detail": check.sentence,
        "detail_key": check.sentence_key,
        "detail_vars": check.sentence_vars,
        "domain": check.domain,
        "url": check.url,
        "facts": _rdap_facts(check.record),
        "disclaimer": RDAP_DISCLAIMER,
        "disclaimer_key": RDAP_DISCLAIMER_KEY,
    }


async def spf_block(domain: str, *, resolve: TxtResolver = resolve_txt) -> dict[str, Any]:
    """Whether the domain publishes an SPF policy, and what it says."""
    import dns.resolver

    try:
        records = await resolve(domain)
    except dns.resolver.NoAnswer:
        records = []
    except Exception as error:  # noqa: BLE001 - every DNS failure is classified below
        failure = _txt_failure(error, domain)
        if failure is None:
            raise
        return failure
    spf = _spf_records(records)
    if not spf:
        return {
            "state": POLICY_NOT_FOUND,
            "record": "",
            "detail_key": "email_spf_no_policy",
            "detail": (
                "The domain publishes TXT records but none of them is an SPF policy, so it "
                "does not say who may send mail as it. That is a fact about the domain's "
                "mail setup, not a verdict on the address."
            ),
        }
    if len(spf) > 1:
        return {
            "state": POLICY_FOUND,
            "record": " ".join(spf),
            "detail_key": "email_spf_multi",
            "detail_vars": {"n": len(spf)},
            "detail": (
                f"The domain publishes {len(spf)} SPF records. More than one is a "
                "misconfiguration: a receiver cannot tell which applies and treats the "
                "policy as broken."
            ),
        }
    record = spf[0]
    return {
        "state": POLICY_FOUND,
        "record": record,
        "detail_key": "email_spf_found",
        "detail": (
            "The domain publishes an SPF policy naming the hosts allowed to send mail as "
            "it; the trailing 'all' term says what a receiver should do with anything else."
        ),
    }


async def dmarc_block(domain: str, *, resolve: TxtResolver = resolve_txt) -> dict[str, Any]:
    """Whether the domain publishes a DMARC policy at ``_dmarc.<domain>``, and what it says."""
    name = f"_dmarc.{domain}"
    import dns.resolver

    try:
        records = await resolve(name)
    except dns.resolver.NoAnswer:
        records = []
    except Exception as error:  # noqa: BLE001 - every DNS failure is classified below
        failure = _txt_failure(error, name)
        if failure is None:
            raise
        return failure
    dmarc = _dmarc_records(records)
    if not dmarc:
        return {
            "state": POLICY_NOT_FOUND,
            "record": "",
            "detail_key": "email_dmarc_no_policy",
            "detail_vars": {"name": name},
            "detail": (
                f"No DMARC policy is published at '{name}', so the domain does not tell "
                "receivers what to do with mail that fails its SPF and DKIM checks. That is "
                "a fact about the domain's mail setup, not a verdict on the address."
            ),
        }
    record = dmarc[0]
    policy = _dmarc_policy(record)
    meaning = _DMARC_MEANING.get(policy, "")
    detail = (
        f"The domain publishes a DMARC policy at '{name}'"
        + (f" asking for p={policy}: {meaning}." if meaning else f" with the policy tag '{policy}'.")
    )
    if "rua=" in record.lower():
        detail += " It also names an address for aggregate reports."
    return {
        "state": POLICY_FOUND,
        "record": record,
        "detail_key": "email_dmarc_policy" if meaning else "email_dmarc_tag",
        "detail_vars": {"name": name, "policy": policy},
        "meaning_key": f"email_dmarc_meaning_{policy}" if meaning else "",
        "rua": "rua=" in record.lower(),
        "detail": detail,
    }


#: Mail providers, by the hostname their MX records end with. A provider is named from
#: the records the domain publishes; nobody is asked, and the domain's own records are
#: the only evidence. Gateways and security front ends (Mimecast, Proofpoint, Barracuda)
#: are deliberately absent: they sit in front of a provider, so naming one as the
#: provider would be wrong. A domain served by one of them reads as unrecognised.
MAIL_PROVIDERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Google", ("google.com", "googlemail.com", "googleusercontent.com")),
    ("Microsoft 365", ("outlook.com", "hotmail.com", "protection.outlook.com")),
    ("Apple iCloud", ("icloud.com", "me.com", "mac.com")),
    ("Proton", ("protonmail.ch", "protonmail.com", "proton.me")),
    ("Zoho", ("zoho.com", "zoho.eu", "zohomail.com", "zohomail.eu")),
    ("Yahoo", ("yahoodns.net", "yahoo.com")),
    ("Fastmail", ("messagingengine.com", "fastmail.com")),
    ("GoDaddy", ("secureserver.net",)),
    ("Yandex", ("yandex.net", "yandex.ru", "yandex.com")),
    ("Mail.ru", ("mail.ru",)),
    ("GMX", ("gmx.net", "gmx.de", "gmx.com", "gmx.at")),
    ("IONOS", ("ionos.com", "kundenserver.de", "1and1.com")),
    ("Amazon WorkMail", ("awsapps.com",)),
    ("Cloudflare Email Routing", ("mx.cloudflare.net",)),
    ("ImprovMX", ("improvmx.com",)),
    ("Tencent", ("qq.com",)),
    ("NetEase", ("163.com", "126.com")),
    ("Mailbox.org", ("mailbox.org",)),
    ("Posteo", ("posteo.de",)),
    ("Tuta", ("tutanota.de", "tutanota.com", "tuta.io")),
)

#: The provider block's two states. There is no ``not_found``: a domain that publishes
#: MX records always has somewhere mail goes, so the honest answer when the hostnames are
#: not recognised is that this build cannot name it.
PROVIDER_FOUND = "found"
PROVIDER_UNKNOWN = "unknown"


def _provider_for(host: str) -> str | None:
    """The provider a single MX hostname belongs to, or None if this build cannot say."""
    name = host.rstrip(".").lower()
    for provider, suffixes in MAIL_PROVIDERS:
        for suffix in suffixes:
            if name == suffix or name.endswith("." + suffix):
                return provider
    return None


def provider_block(mx: dict[str, Any]) -> dict[str, Any]:
    """Who runs the domain's mail, inferred from the MX hostnames and nothing else.

    The lowest priority number is the exchanger that is tried first, so the provider is
    read from that one. A domain whose records name more than one provider is reported
    with the first, and the block says so rather than pretending there is one answer.
    """
    if mx.get("state") != MX_FOUND:
        return {"state": PROVIDER_UNKNOWN, "name": None, "host": None, "mixed": False}
    records = mx.get("records") or []
    if not records:
        return {"state": PROVIDER_UNKNOWN, "name": None, "host": None, "mixed": False}
    ordered = sorted(records, key=lambda r: r.get("priority", 0))
    names: list[str] = []
    first: tuple[str, str] | None = None
    for record in ordered:
        provider = _provider_for(record.get("host", ""))
        if provider is None:
            continue
        if first is None:
            first = (provider, record.get("host", ""))
        if provider not in names:
            names.append(provider)
    if first is None:
        return {"state": PROVIDER_UNKNOWN, "name": None, "host": None, "mixed": False}
    return {
        "state": PROVIDER_FOUND,
        "name": first[0],
        "host": first[1],
        "mixed": len(names) > 1,
        "others": names[1:],
    }


def syntax_block(address: str) -> dict[str, Any]:
    """Whether the address has the shape the rest of the build accepts, and what shape.

    This is the same check the request path applies to a target before a run is created
    (``EMAIL_PATTERN``), so the panel can never say an address is malformed after the run
    accepted it. It is a shape check, not a delivery check: whether the domain takes mail
    is the MX block's question.
    """
    from app.collectors.identifiers import EMAIL_PATTERN

    ok = bool(re.match(EMAIL_PATTERN, address or ""))
    return {"state": MX_FOUND if ok else MX_NOT_FOUND}


async def email_panel(
    address: str,
    *,
    resolve: MxResolver = resolve_mx,
    resolve_text: TxtResolver = resolve_txt,
    fetch: RdapFetch = _default_rdap_fetch,
    breach_check: Callable[[str], Awaitable[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """One address, as the panel renders it: its own facts, and its domain's mail setup."""
    normalized = (address or "").strip().lower()
    local_part, _, domain = normalized.partition("@")
    role = local_part in ROLE_LOCAL_PARTS
    disposable = domain in DISPOSABLE_DOMAINS
    breaches = await breach_check(normalized) if breach_check else None
    mx = await mx_block(domain, resolve=resolve)
    panel = {
        "normalized": normalized,
        "local_part": local_part,
        "domain": domain,
        "role": {
            "is_role": role,
            "detail_key": "email_role_yes" if role else "email_role_no",
            "detail_vars": {"local": local_part},
            "detail": (
                f"'{local_part}' is a functional mailbox: a message sent here reaches a role "
                "rather than a person."
                if role
                else f"'{local_part}' is not one of the conventional functional mailboxes."
            ),
        },
        "disposable": {
            "is_disposable": disposable,
            "detail_key": "email_disposable_yes" if disposable else "email_disposable_no",
            "detail_vars": {"domain": domain},
            "detail": (
                f"'{domain}' is on the offline list of throwaway mail providers. The list is "
                "static and incomplete: a domain missing from it is not a domain that keeps "
                "an address."
                if disposable
                else f"'{domain}' is not on the offline list of throwaway mail providers. "
                "That list is static and incomplete, so this is not a statement that the "
                "domain is a permanent one."
            ),
        },
        "syntax": syntax_block(normalized),
        "mx": mx,
        "provider": provider_block(mx),
        "spf": await spf_block(domain, resolve=resolve_text),
        "dmarc": await dmarc_block(domain, resolve=resolve_text),
        "rdap": await rdap_block(domain, fetch=fetch),
        "notes": [
            "Everything on this panel is about the address and its domain. None of it says "
            "whether an account exists: that is what a platform check reports.",
        ],
    }
    if breaches is not None:
        panel["breaches"] = breaches
    return panel
