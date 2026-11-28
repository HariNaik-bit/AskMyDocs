#!/bin/sh
set -eu

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
    python -m alembic upgrade head
fi

exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
    --workers 1 --timeout-graceful-shutdown 90 --no-access-log
