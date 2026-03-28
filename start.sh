#!/bin/bash
# Production startup — uses gunicorn with 2 workers.
# For local dev, use: python3 app.py

set -e

PORT=${PORT:-5050}
WORKERS=${WEB_CONCURRENCY:-2}

echo "Starting Ad Library Analyzer on port $PORT with $WORKERS workers..."

exec gunicorn app:app \
  --bind "0.0.0.0:$PORT" \
  --workers "$WORKERS" \
  --timeout 120 \
  --access-logfile - \
  --error-logfile - \
  --log-level info
