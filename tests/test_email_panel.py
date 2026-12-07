"""The email panel: the address's own facts, and its domain's mail policies."""

from __future__ import annotations

import re

import dns.exception
import dns.resolver
import pytest

from app.results import panels
from app.results.email import (
    MX_FOUND,
    MX_NOT_FOUND,
    MX_UNKNOWN,
    PROVIDER_FOUND,
    PROVIDER_UNKNOWN,
    dmarc_block,
    email_panel,
    mx_block,
    provider_block,
    rdap_block,
    spf_block,
    syntax_block,
)


def _resolver(records):
    async def resolve(domain: str):
        return records

    return resolve


def _txt(records):
    """A TXT resolver that answers with these records, keyed by the name asked for."""

    async def resolve(name: str):
        if isinstance(records, dict):
            if name not in records:
                raise dns.resolver.NXDOMAIN()
            return records[name]
        return records

    return resolve


def _rdap(status=404, body=""):
    """An RDAP fetcher that answers with this status and body, and records the URL."""

    async def fetch(url: str):
        fetch.urls.append(url)
        return status, body

    fetch.urls = []
    return fetch


def _raiser(error):
    async def resolve(domain: str):
        raise error

    return resolve


async def test_found_reports_every_exchanger_with_its_priority() -> None:
    block = await mx_block(
        "example.com", resolve=_resolver([(10, "mx1.example.com"), (20, "mx2.example.com")])
    )
    assert block["state"] == MX_FOUND
    assert block["records"] == [
        {"priority": 10, "host": "mx1.example.com"},
        {"priority": 20, "host": "mx2.example.com"},
    ]
    assert "2 mail exchanger" in block["detail"]


async def test_a_domain_that_resolves_without_mx_is_not_a_dead_address() -> None:
    block = await mx_block("example.com", resolve=_raiser(dns.resolver.NoAnswer()))
    assert block["state"] == MX_NOT_FOUND
    assert block["records"] == []
    assert "A record" in block["detail"]
    assert "not evidence that the address is dead" in block["detail"]


@pytest.mark.parametrize(
    "error",
    [
        dns.exception.Timeout(),
        dns.resolver.NoNameservers(),
        dns.resolver.NXDOMAIN(),
        OSError("network down"),
    ],
)
async def test_a_failed_lookup_is_unknown_and_never_not_found(error) -> None:
    block = await mx_block("example.com", resolve=_raiser(error))
    assert block["state"] == MX_UNKNOWN
    assert block["state"] != MX_NOT_FOUND
    assert block["records"] == []


async def test_the_panel_names_the_domain_and_the_local_part() -> None:
    panel = await email_panel("Hisham@Example.COM", resolve=_resolver([(5, "mx.example.com")]), resolve_text=_txt([]), fetch=_rdap())
    assert panel["normalized"] == "hisham@example.com"
    assert panel["domain"] == "example.com"
    assert panel["local_part"] == "hisham"
    assert panel["role"]["is_role"] is False
    assert panel["mx"]["state"] == MX_FOUND


async def test_a_role_mailbox_is_stated_as_a_property_of_the_address() -> None:
    for local in ("admin", "postmaster", "noreply", "no-reply", "abuse"):
        panel = await email_panel(f"{local}@example.com", resolve=_resolver([(5, "mx.example.com")]), resolve_text=_txt([]), fetch=_rdap())
        assert panel["role"]["is_role"] is True, local
        assert "role" in panel["role"]["detail"]


async def test_a_throwaway_provider_is_named_and_the_list_is_called_incomplete() -> None:
    panel = await email_panel("someone@mailinator.com", resolve=_resolver([(5, "mx.example.com")]), resolve_text=_txt([]), fetch=_rdap())
    assert panel["disposable"]["is_disposable"] is True
    assert "incomplete" in panel["disposable"]["detail"]

    ordinary = await email_panel("someone@example.com", resolve=_resolver([(5, "mx.example.com")]), resolve_text=_txt([]), fetch=_rdap())
    assert ordinary["disposable"]["is_disposable"] is False
    assert "static and incomplete" in ordinary["disposable"]["detail"]


async def test_the_panel_never_claims_to_know_whether_an_account_exists() -> None:
    panel = await email_panel("someone@example.com", resolve=_resolver([(5, "mx.example.com")]), resolve_text=_txt([]), fetch=_rdap())
    assert any("whether an account exists" in note for note in panel["notes"])


async def test_the_page_renders_the_email_panel(client, db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """An email run shows the panel next to the other identifier blocks."""
    from app.web import pages

    async def fake_panel(address: str, **_kwargs):
        return {
            "normalized": address,
            "local_part": address.split("@")[0],
            "domain": address.split("@")[1],
            "role": {
                "is_role": False,
                "detail_key": "email_role_no",
                "detail_vars": {"local": address.split("@")[0]},
                "detail": "not a functional mailbox",
            },
            "disposable": {
                "is_disposable": False,
                "detail_key": "email_disposable_no",
                "detail_vars": {"domain": address.split("@")[1]},
                "detail": "not on the offline list",
            },
            "syntax": {"state": "found"},
            "mx": {
                "state": "found",
                "records": [{"priority": 10, "host": "mx.example.com"}],
                "detail_key": "email_mx_found",
                "detail_vars": {"n": 1},
                "detail": "The domain publishes 1 mail exchanger.",
            },
            "provider": {"state": "found", "name": "Example Mail", "host": "mx.example.com", "mixed": False, "others": []},
            "spf": {"state": "found", "record": "v=spf1 include:_spf.example.com -all", "detail": "SPF is published."},
            "dmarc": {"state": "not_found", "record": "", "detail": "No DMARC policy is published."},
            "rdap": {
                "state": "found",
                "detail": "The registry published a record for the domain.",
                "domain": "example.com",
                "url": "https://rdap.example/domain/example.com",
                "facts": [{"label": "Registrar", "value": "Example Registrar"}],
                "disclaimer": "RDAP is the registration data a registry publishes.",
            },
            "notes": ["Nothing here says whether an account exists."],
        }

    monkeypatch.setattr(panels, "email_panel", fake_panel)
    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "email", "value": "hisham@example.com"}]},
    )
    assert created.status_code == 201, created.text
    page = await client.get(f"/investigations/{created.json()['id']}")
    assert page.status_code == 200, page.text
    body = page.text
    assert "Email analysis" in body
    assert "Mail exchangers" in body
    assert "mx.example.com" in body
    assert "SPF policy" in body
    assert "Registration (RDAP)" in body
    assert "Example Registrar" in body
    assert "v=spf1 include:_spf.example.com -all" in body
    assert "DMARC policy" in body


# ---- SPF and DMARC
#
# Same three states as MX, and the same reading: an absent policy is a fact about the
# domain's mail setup. It is never reported as a verdict on the address.


async def test_spf_present_reports_the_policy_text() -> None:
    block = await spf_block(
        "example.com",
        resolve=_txt(["v=spf1 include:_spf.example.com ~all", "google-site-verification=abc"]),
    )
    assert block["state"] == MX_FOUND
    assert block["record"] == "v=spf1 include:_spf.example.com ~all"
    assert "allowed to send mail" in block["detail"]


async def test_spf_absent_says_absent_and_does_not_touch_the_address() -> None:
    block = await spf_block("example.com", resolve=_txt(["google-site-verification=abc"]))
    assert block["state"] == MX_NOT_FOUND
    assert block["record"] == ""
    assert "not a verdict on the address" in block["detail"]


async def test_two_spf_records_are_reported_as_a_misconfiguration() -> None:
    block = await spf_block(
        "example.com", resolve=_txt(["v=spf1 -all", "v=spf1 include:mail.example.com ~all"])
    )
    assert block["state"] == MX_FOUND
    assert "2 SPF records" in block["detail"]
    assert "misconfiguration" in block["detail"]


async def test_dmarc_is_read_from_its_own_name_and_the_policy_is_explained() -> None:
    seen: list[str] = []

    async def resolve(name: str):
        seen.append(name)
        return ["v=DMARC1; p=reject; rua=mailto:dmarc@example.com"]

    block = await dmarc_block("example.com", resolve=resolve)
    assert seen == ["_dmarc.example.com"]
    assert block["state"] == MX_FOUND
    assert "p=reject" in block["detail"]
    assert "refuse" in block["detail"]
    assert "aggregate reports" in block["detail"]


async def test_dmarc_absent_at_its_own_name_is_absent_not_unknown() -> None:
    async def resolve(name: str):
        raise dns.resolver.NXDOMAIN()

    block = await dmarc_block("example.com", resolve=resolve)
    assert block["state"] == MX_NOT_FOUND
    assert block["record"] == ""
    assert "_dmarc.example.com" in block["detail"]


@pytest.mark.parametrize("error", [dns.exception.Timeout(), dns.resolver.NoNameservers(), OSError("down")])
async def test_a_failed_txt_lookup_is_unknown_for_both_policies(error) -> None:
    for block in (
        await spf_block("example.com", resolve=_raiser(error)),
        await dmarc_block("example.com", resolve=_raiser(error)),
    ):
        assert block["state"] == MX_UNKNOWN
        assert block["record"] == ""
        assert block["state"] != MX_NOT_FOUND


async def test_the_panel_carries_both_policies_beside_the_exchangers() -> None:
    panel = await email_panel(
        "hisham@example.com",
        resolve=_resolver([(10, "mx.example.com")]),
        resolve_text=_txt(
            {
                "example.com": ["v=spf1 -all"],
                "_dmarc.example.com": ["v=DMARC1; p=none"],
            }
        ),
        fetch=_rdap(),
    )
    assert panel["mx"]["state"] == MX_FOUND
    assert panel["spf"]["state"] == MX_FOUND
    assert panel["dmarc"]["state"] == MX_FOUND
    assert panel["dmarc"]["record"] == "v=DMARC1; p=none"


async def test_the_report_document_carries_mx_spf_and_dmarc(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The exported report prints the three domain policies beside the address facts."""
    from app.web import pages

    async def fake_panel(address: str, **_kwargs):
        return {
            "normalized": address,
            "local_part": address.split("@")[0],
            "domain": address.split("@")[1],
            "role": {
                "is_role": False,
                "detail_key": "email_role_no",
                "detail_vars": {"local": address.split("@")[0]},
                "detail": "not a functional mailbox",
            },
            "disposable": {
                "is_disposable": False,
                "detail_key": "email_disposable_no",
                "detail_vars": {"domain": address.split("@")[1]},
                "detail": "not on the offline list",
            },
            "syntax": {"state": "found"},
            "mx": {
                "state": "found",
                "records": [{"priority": 10, "host": "mx.example.com"}],
                "detail_key": "email_mx_found",
                "detail_vars": {"n": 1},
                "detail": "The domain publishes 1 mail exchanger.",
            },
            "provider": {"state": "found", "name": "Example Mail", "host": "mx.example.com", "mixed": False, "others": []},
            "spf": {"state": "found", "record": "v=spf1 -all", "detail": "SPF is published."},
            "dmarc": {
                "state": "found",
                "record": "v=DMARC1; p=reject",
                "detail": "The domain publishes a DMARC policy asking for p=reject.",
            },
            "rdap": {
                "state": "found",
                "detail": "The registry published a record for the domain.",
                "domain": "example.com",
                "url": "https://rdap.example/domain/example.com",
                "facts": [{"label": "Registrar", "value": "Example Registrar"}],
                "disclaimer": "RDAP is the registration data a registry publishes.",
            },
            "notes": ["Nothing here says whether an account exists."],
        }

    monkeypatch.setattr(panels, "email_panel", fake_panel)
    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "email", "value": "hisham@example.com"}]},
    )
    assert created.status_code == 201, created.text
    page = await client.get(f"/investigations/{created.json()['id']}/document")
    assert page.status_code == 200, page.text
    body = page.text
    assert "mx.example.com" in body
    assert "v=spf1 -all" in body
    assert "v=DMARC1; p=reject" in body


async def test_an_email_run_with_no_phone_still_prints_its_own_panel(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The email block is not nested inside the phone one: an email run shows it alone."""
    from app.web import pages

    async def fake_panel(address: str, **_kwargs):
        return {
            "normalized": address,
            "local_part": address.split("@")[0],
            "domain": address.split("@")[1],
            "role": {
                "is_role": False,
                "detail_key": "email_role_no",
                "detail_vars": {"local": address.split("@")[0]},
                "detail": "not a functional mailbox",
            },
            "disposable": {
                "is_disposable": False,
                "detail_key": "email_disposable_no",
                "detail_vars": {"domain": address.split("@")[1]},
                "detail": "not on the offline list",
            },
            "mx": {"state": "not_found", "records": [], "detail": "No MX is published."},
            "spf": {"state": "not_found", "record": "", "detail": "No SPF is published."},
            "dmarc": {"state": "unknown", "record": "", "detail": "The TXT lookup timed out."},
            "rdap": {
                "state": "unknown",
                "detail": "The registry could not be asked.",
                "domain": "example.com",
                "url": None,
                "facts": [],
                "disclaimer": "RDAP is the registration data a registry publishes.",
            },
            "notes": ["Nothing here says whether an account exists."],
        }

    monkeypatch.setattr(panels, "email_panel", fake_panel)
    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "email", "value": "someone@example.com"}]},
    )
    assert created.status_code == 201, created.text
    page = await client.get(f"/investigations/{created.json()['id']}/document")
    assert page.status_code == 200, page.text
    body = page.text
    assert "Phone analysis" not in body
    assert "Email analysis" in body
    assert "None published" in body
    assert "Could not check" in body


# ---- RDAP, folded into the same panel
#
# The registration data sits with the other three domain facts, and it keeps the same
# three states: a registry that could not be asked is unknown with its reason in place,
# never a row that quietly disappears.

RDAP_RECORD = {
    "handle": "2336799_DOMAIN_COM-VRSN",
    "status": ["client transfer prohibited"],
    "events": [
        {"eventAction": "registration", "eventDate": "2007-10-09T18:20:50Z"},
        {"eventAction": "expiration", "eventDate": "2028-10-09T18:20:50Z"},
        {"eventAction": "last changed", "eventDate": "2024-09-07T09:12:11Z"},
    ],
    "entities": [
        {
            "roles": ["registrar"],
            "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "MarkMonitor Inc."]]],
        }
    ],
    "nameservers": [{"ldhName": "DNS1.P08.NSONE.NET"}, "DNS2.P08.NSONE.NET"],
}


async def test_rdap_present_asks_the_registry_and_prints_the_few_facts_that_matter() -> None:
    import json

    fetch = _rdap(200, json.dumps(RDAP_RECORD))
    block = await rdap_block("example.com", fetch=fetch)

    assert block["state"] == "found"
    assert fetch.urls == ["https://rdap.verisign.com/com/v1/domain/example.com"]
    facts = {fact["label"]: fact["value"] for fact in block["facts"]}
    assert facts["Registrar"] == "MarkMonitor Inc."
    assert facts["Registered"] == "2007-10-09T18:20:50Z"
    assert facts["Expires"] == "2028-10-09T18:20:50Z"
    # parse_record lower-cases nameserver names, the way a registry's own comparison does.
    assert facts["Nameservers"] == "dns1.p08.nsone.net, dns2.p08.nsone.net"
    assert "does not say who owns" in block["disclaimer"]


async def test_rdap_absent_is_a_state_of_its_own_and_not_a_missing_row() -> None:
    block = await rdap_block("example.com", fetch=_rdap(404, ""))

    assert block["state"] == "not_found"
    assert block["facts"] == []
    assert block["detail"]


async def test_a_registry_that_cannot_be_asked_says_so_in_place() -> None:
    async def fetch(url: str):
        raise OSError("network down")

    block = await rdap_block("example.com", fetch=fetch)

    assert block["state"] == "unknown"
    assert block["facts"] == []
    assert "network down" in block["detail"] or "could not" in block["detail"].lower()


async def test_the_panel_carries_rdap_beside_mx_spf_and_dmarc() -> None:
    import json

    panel = await email_panel(
        "hisham@example.com",
        resolve=_resolver([(10, "mx.example.com")]),
        resolve_text=_txt({"example.com": ["v=spf1 -all"], "_dmarc.example.com": ["v=DMARC1; p=none"]}),
        fetch=_rdap(200, json.dumps(RDAP_RECORD)),
    )
    assert panel["rdap"]["state"] == "found"
    assert panel["mx"]["state"] == "found"
    assert panel["spf"]["state"] == "found"
    assert panel["dmarc"]["state"] == "found"


# ---- the provider, read from the domain's own MX records

def test_the_provider_is_named_from_the_first_mail_exchanger_the_domain_publishes() -> None:
    """The panel says Google because the domain's own records say Google, nothing else."""
    block = provider_block(
        {
            "state": MX_FOUND,
            "records": [
                {"priority": 20, "host": "alt2.gmail-smtp-in.l.google.com"},
                {"priority": 5, "host": "gmail-smtp-in.l.google.com"},
            ],
        }
    )
    assert block["state"] == PROVIDER_FOUND
    assert block["name"] == "Google"
    assert block["host"] == "gmail-smtp-in.l.google.com"
    assert block["mixed"] is False


def test_a_second_provider_in_the_records_is_named_rather_than_hidden() -> None:
    block = provider_block(
        {
            "state": MX_FOUND,
            "records": [
                {"priority": 10, "host": "example-com.mail.protection.outlook.com"},
                {"priority": 20, "host": "mx.zoho.com"},
            ],
        }
    )
    assert block["name"] == "Microsoft 365"
    assert block["mixed"] is True
    assert block["others"] == ["Zoho"]


def test_a_domain_running_its_own_mail_server_is_unknown_not_guessed() -> None:
    """A gateway or a self-hosted server must not be labelled with the nearest name."""
    block = provider_block({"state": MX_FOUND, "records": [{"priority": 10, "host": "mx1.mailguard.example"}]})
    assert block["state"] == PROVIDER_UNKNOWN
    assert block["name"] is None


def test_no_mail_exchangers_means_no_provider_claim() -> None:
    for state in (MX_NOT_FOUND, MX_UNKNOWN):
        block = provider_block({"state": state, "records": []})
        assert block["state"] == PROVIDER_UNKNOWN


async def test_the_panel_carries_the_provider_and_the_syntax_it_accepted() -> None:
    panel = await email_panel(
        "Hisham@Gmail.com",
        resolve=_resolver([(5, "gmail-smtp-in.l.google.com")]),
        resolve_text=_txt([]),
        fetch=_rdap(),
    )
    assert panel["provider"]["name"] == "Google"
    assert panel["syntax"]["state"] == MX_FOUND


def test_the_syntax_check_is_the_one_the_request_path_applies() -> None:
    """The panel must never call malformed an address the run accepted."""
    from app.collectors.identifiers import EMAIL_PATTERN

    for address in ("someone@example.com", "a.b+c@sub.example.co.uk"):
        assert re.match(EMAIL_PATTERN, address)
        assert syntax_block(address)["state"] == MX_FOUND
    for address in ("a@b", "a@@b.com", "a b@example.com", ""):
        assert not re.match(EMAIL_PATTERN, address)
        assert syntax_block(address)["state"] == MX_NOT_FOUND


def test_both_languages_name_the_provider_and_the_syntax() -> None:
    from app.web.i18n import ar, en

    for key in (
        "email_syntax",
        "email_syntax_found",
        "email_syntax_not_found",
        "email_syntax_detail",
        "email_provider",
        "email_provider_unknown",
        "email_provider_from",
        "email_provider_unknown_detail",
        "email_provider_mixed",
    ):
        assert key in en.STRINGS, key
        assert key in ar.STRINGS, key
        assert ar.STRINGS[key] != en.STRINGS[key], key
    assert "{name}" in en.STRINGS["email_provider_from"]
    assert "{host}" in en.STRINGS["email_provider_from"]
    assert "{name}" in ar.STRINGS["email_provider_from"]


async def test_the_panel_speaks_the_page_language(client, db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """An Arabic page must not carry an English sentence from the email panel.

    The block details are sentences, not codes: they are chosen by key so the page's own
    language is the one the reader gets. A detail that came back in English would show up
    here as Latin words inside an otherwise Arabic panel.
    """
    real = panels.email_panel

    async def panel(address: str, **kwargs):
        return await real(
            address,
            resolve=_resolver([(5, "gmail-smtp-in.l.google.com")]),
            resolve_text=_txt([]),
            fetch=_rdap(),
        )

    monkeypatch.setattr(panels, "email_panel", panel)
    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "email", "value": "someone@gmail.com"}]},
    )
    assert created.status_code == 201, created.text
    page = await client.get(f"/investigations/{created.json()['id']}?lang=ar")
    assert page.status_code == 200, page.text
    body = page.text
    # the panel's own sentences, in Arabic
    assert "صندوق وظيفي" in body
    assert "سيرفر بريد" in body or "سجلات MX" in body
    for english in (
        "does not match any conventional functional mailbox",
        "is not on the offline list of throwaway",
        "mail for it is delivered to the lowest",
        "publishes an SPF policy naming the hosts",
        "No DMARC policy is published at",
        # the RDAP block, whose sentences are built in app/results/domain.py
        "which is the registry saying it holds no record",
        "RDAP is the registration data a registry publishes",
        "Registry handle",
    ):
        assert english not in body, english
    # and the RDAP sentence itself is the Arabic one
    assert "مفيش عنده سجل بالاسم" in body or "خدمة RDAP" in body


async def test_the_registry_values_are_laid_out_left_to_right_on_an_arabic_page(client, db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A value like "MarkMonitor Inc." keeps its full stop at the end on an RTL line.

    In a right-to-left line a trailing full stop is a neutral character and moves to the
    start, so the value reads as ".MarkMonitor Inc". The cell is marked as a left-to-right
    run and the value itself is left exactly as the registry wrote it.
    """
    import json

    real = panels.email_panel

    async def panel(address: str, **kwargs):
        return await real(
            address,
            resolve=_resolver([(5, "gmail-smtp-in.l.google.com")]),
            resolve_text=_txt([]),
            fetch=_rdap(200, json.dumps(RDAP_RECORD)),
        )

    monkeypatch.setattr(panels, "email_panel", panel)
    created = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "email", "value": "someone@gmail.com"}]},
    )
    assert created.status_code == 201, created.text
    body = (await client.get(f"/investigations/{created.json()['id']}?lang=ar")).text
    assert '<dd class="mono ltr">MarkMonitor Inc.</dd>' in body
    assert "المسجّل" in body


def test_the_rdap_sentence_is_chosen_by_key_not_built_as_english() -> None:
    """Every RDAP answer carries the key of its sentence, so a page can say it in Arabic."""
    from app.results.domain import DISCLAIMER_KEY, DomainCheck

    check = DomainCheck(
        domain="example.com",
        tld="com",
        state="found",
        sentence="The RDAP service at rdap.example answered 200 for example.com.",
        sentence_key="rdap_found",
        sentence_vars={"host": "rdap.example", "name": "example.com"},
    )
    payload = check.to_dict()
    assert payload["note_key"] == "rdap_found"
    assert payload["note_vars"] == {"host": "rdap.example", "name": "example.com"}
    assert payload["disclaimer_key"] == DISCLAIMER_KEY

    from app.web.i18n import ar, en

    for key in (
        "rdap_disclaimer",
        "rdap_found",
        "rdap_not_found",
        "rdap_unreachable",
        "rdap_not_json",
        "rdap_redirect",
        "rdap_other",
        "rdap_http_only",
        "rdap_no_service",
        "rdap_not_a_domain",
        "rdap_fact_registry_handle",
        "rdap_fact_registrar",
        "rdap_fact_registered",
        "rdap_fact_expires",
        "rdap_fact_last_changed",
        "rdap_fact_status",
        "rdap_fact_nameservers",
    ):
        assert key in en.STRINGS, key
        assert key in ar.STRINGS, key
        assert ar.STRINGS[key] != en.STRINGS[key], key


def test_a_block_sentence_never_takes_the_key_of_a_state_word() -> None:
    """The panel prints the state word from the same catalogue the sentences live in.

    A sentence that took the state word's key would print a paragraph where the page
    says "Found", which is how one shipped once.
    """
    from app.web.i18n import ar, en

    for catalogue in (en.STRINGS, ar.STRINGS):
        for key in ("email_mx_found", "email_mx_not_found", "email_mx_unknown"):
            assert len(catalogue[key]) < 40, key
            assert "{" not in catalogue[key], key
