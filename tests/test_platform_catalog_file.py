"""The measured catalog is inert data; these tests keep its counts one fact."""

from __future__ import annotations

import json
from pathlib import Path

from app.collectors import exclusions

FILE = Path(__file__).resolve().parents[1] / "phase3-evidence" / "platform-catalog-2026-12-06.json"


def _data() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def test_the_stated_counts_are_the_rows() -> None:
    d = _data()
    c = d["counts"]
    assert c["strict"] == len(d["strict"])
    assert c["status_pair"] == len(d["status_pair"])
    assert c["status_only"] == len(d["status_only"])
    assert c["entries"] == c["strict"] + c["status_pair"] + c["status_only"]
    assert c["blocked_403_both"] == len(d["blocked_403_both"])
    assert c["tracehound_merged_into_wmn"] == len(d["merged_duplicates"])
    assert c["tracehound_already_live"] == len(d["already_live"])


def test_names_are_unique_and_every_pair_is_200_then_404() -> None:
    d = _data()
    rows = d["strict"] + d["status_pair"] + d["status_only"]
    names = [r["name"].casefold() for r in rows]
    assert len(names) == len(set(names))
    http_only = set(d["http_only"])
    for r in rows:
        assert r["existing"][1] == 200 and r["absent"][1] == 404, r["name"]
        assert r["sources"]
        # A template that is only reachable over http is a fact about the site, so it is
        # recorded in http_only rather than dropped or silently upgraded to https.
        assert r["template"].startswith(("http://", "https://")), r["name"]
        if r["template"].startswith("http://"):
            assert r["name"] in http_only, r["name"]
        else:
            assert r["name"] not in http_only, r["name"]


def test_the_blocked_list_is_not_admitted_and_attribution_travels() -> None:
    d = _data()
    admitted = {r["name"].casefold() for r in d["strict"] + d["status_pair"] + d["status_only"]}
    overlap = admitted & {b["name"].casefold() for b in d["blocked_403_both"]}
    # Two probes disagreeing about one site is worth keeping, but only when the file says
    # so: an undeclared overlap is a site that was admitted on evidence another pass
    # contradicts.
    declared = {x["name"].casefold() for x in d["disagreements"]}
    assert overlap <= declared, overlap - declared
    assert "CC BY-SA 4.0" in d["license"] and "WhatsMyName" in d["license"]


def test_the_catalog_does_not_move_the_census() -> None:
    assert exclusions.counts()["examined"] == len(exclusions.platforms())
