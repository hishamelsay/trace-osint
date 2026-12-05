#!/usr/bin/env bash
# Capture the Phase 1 acceptance evidence: real HTTP calls against a real server.
# Every artefact this script writes is quoted in the Phase 1 report.
set -uo pipefail
cd "$(dirname "$0")/.."
OUT=phase1-evidence
mkdir -p "$OUT"
rm -f trace_osint.db

./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-level info > "$OUT/server.log" 2>&1 &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null' EXIT

for _ in $(seq 1 60); do
  curl -s -o /dev/null http://127.0.0.1:8000/api/health && break
  sleep 0.25
done

curl -s -i http://127.0.0.1:8000/api/health > "$OUT/01_health.txt"

curl -s -i -X POST http://127.0.0.1:8000/api/investigations \
  -H 'Content-Type: application/json' \
  -d '{"label":"phase-1 acceptance","targets":[{"kind":"username","value":"@Torvalds"},{"kind":"email","value":"Person@Example.COM"},{"kind":"phone","value":"01001234567"}]}' \
  > "$OUT/02_post_investigation.txt"

ID=$(./.venv/bin/python - "$OUT/02_post_investigation.txt" <<'PYID'
import json, sys

raw = open(sys.argv[1]).read()
body = raw.split("\n\n", 1)[-1]
print(json.loads(body)["id"])
PYID
)
echo "$ID" > "$OUT/investigation_id.txt"

curl -s -i "http://127.0.0.1:8000/api/investigations" > "$OUT/03_list.txt"
curl -s -i "http://127.0.0.1:8000/api/investigations/$ID" > "$OUT/04_detail.txt"
curl -s -i -X POST http://127.0.0.1:8000/api/investigations \
  -H 'Content-Type: application/json' \
  -d '{"targets":[{"kind":"username","value":"ab"},{"kind":"email","value":"not-an-email"}]}' \
  > "$OUT/05_validation_error.txt"
curl -s -i "http://127.0.0.1:8000/api/investigations/does-not-exist" > "$OUT/06_not_found.txt"
curl -s -i "http://127.0.0.1:8000/openapi.json" > "$OUT/07_openapi.json"

./.venv/bin/python - "$OUT/08_sqlite_dump.txt" <<'PYDUMP'
import sqlite3, sys

con = sqlite3.connect("trace_osint.db")
out = ["tables: " + ", ".join(r[0] for r in con.execute(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"))]
for table in ("investigations", "targets", "sources", "findings"):
    count = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    out.append(f"\n-- {table}: {count} row(s)")
    cursor = con.execute(f"SELECT * FROM {table}")
    columns = [d[0] for d in cursor.description]
    for index, row in enumerate(cursor.fetchall(), start=1):
        out.append(f"  [{index}]")
        for column, value in zip(columns, row):
            out.append(f"      {column:18s} = {'' if value is None else value}")
out.append("\nnote: this dump uses its own sqlite3 connection, whose foreign_keys "
           "pragma is off by default; the application engine enables it per connection "
           "(see 10_foreign_keys.txt).")
open(sys.argv[1], "w").write("\n".join(out) + "\n")
PYDUMP

./.venv/bin/python - "$OUT/09_api_docs.png" <<'PYSHOT'
import asyncio, sys

from playwright.async_api import async_playwright


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox"])
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8000/docs", wait_until="networkidle")
        await page.screenshot(path=sys.argv[1], full_page=False)
        print("screenshot:", await page.title())
        await browser.close()


asyncio.run(main())
PYSHOT

kill $SERVER_PID 2>/dev/null
wait $SERVER_PID 2>/dev/null
echo "evidence captured in $OUT"
