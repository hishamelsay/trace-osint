#!/usr/bin/env bash
# Start the development server on 127.0.0.1:8000 with a single worker.
# One worker is required: the in-process event bus does not span processes.
set -euo pipefail
cd "$(dirname "$0")/.."
exec ./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
