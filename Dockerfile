# TRACE OSINT in one container.
#
#   docker compose up --build      then open http://127.0.0.1:8000/
#
# The image carries the application and the migration chain, nothing else: no
# tests, no evidence captures, no virtual environment. The start command applies
# the migrations and then starts uvicorn, in that order, because the application
# refuses to serve a database that is not at the schema head it ships.
#
# One process, one worker. The event bus behind the live progress stream is in
# memory, so a second worker would serve subscribers that never see an event.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TRACE_DATABASE_URL=sqlite+aiosqlite:////data/trace.db \
    TRACE_LOG_FORMAT=json

WORKDIR /srv/trace

# Dependencies first, so a code change does not rebuild them.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# The application, the migration chain, and the Alembic configuration that
# points at it. migrations/env.py imports the application package, so both are
# needed for `alembic upgrade head` to run.
COPY alembic.ini ./
COPY app ./app
COPY migrations ./migrations

# The database file lives on a volume; the process runs as a user that owns it.
RUN useradd --system --uid 10001 --create-home trace \
    && mkdir -p /data \
    && chown trace:trace /data
USER trace

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
