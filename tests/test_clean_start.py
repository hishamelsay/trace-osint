"""A clean checkout reports the same catalog numbers with no environment set.

The pages printed 14 where the catalog holds 404, because the imported catalog and the
self-check report were only read when a variable named them. A deployment that forgot
one variable looked like a smaller product, and the number on screen was an accident of
configuration. Both paths now default to the files this repository ships, and this test
is what keeps it that way: it runs a fresh interpreter with every TRACE_ variable
removed, so anyone who reintroduces the manual step turns it red.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

READ = """
import json
from app.core.config import Settings
from app.web.pages import _catalog
settings = Settings(_env_file=None)
catalog = _catalog([], settings)
print(json.dumps({
    "catalog": catalog["username_catalog"],
    "contactable": catalog["username_contactable"],
    "verified": catalog["username_verified"],
    "report": settings.selfcheck_report_path,
}))
"""


def test_a_clean_start_reports_the_catalog_numbers() -> None:
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("TRACE_")
    }
    environment["PYTHONPATH"] = str(ROOT)
    completed = subprocess.run(
        [sys.executable, "-c", READ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    numbers = json.loads(completed.stdout.strip().splitlines()[-1])

    # Counted from the files this build ships: 406 username platforms load (the catalog
    # file lists github, gitea and huggingface twice and the registry keeps the reviewed
    # one), 180 of them are asked (enabled, plus verified AND terms allow AND robots.txt
    # permits), and 381 carry a verified verdict in the merged self-check report.
    #
    # Five platforms joined the catalog in this release: X, YouTube, TikTok and Telegram
    # ship enabled (+4 asked), and LinkedIn ships registered and disabled because it can
    # only confirm, so it is in the 406 and in neither the asked set nor the 381. That is
    # why the asked count moved by four and the verified count did not move at all.
    assert numbers["catalog"] == 406, "the shipped catalog must load with no variable set"
    assert numbers["contactable"] == 180
    assert numbers["verified"] == 381
    assert numbers["report"].endswith("docs/selfcheck-report.json"), (
        "the report must default to the file this repository ships"
    )
