#!/bin/sh
# Start-up sequence for the LogSense API container.
#   serve   (default) migrate, recover interrupted uploads, then run the API
#   migrate run database migrations only
#   <cmd>   anything else is executed as-is (e.g. a shell for debugging)
set -eu

prepare() {
  echo "Applying database migrations..."
  alembic upgrade head
  # Uploads are processed inside the API process; any left half-done by a previous
  # container are marked failed. Runs once, before workers start, on purpose.
  python -m app.cli recover-interrupted
}

case "${1:-serve}" in
  serve)
    prepare
    echo "Starting API with ${WEB_CONCURRENCY} worker(s)..."
    # PORT is set by hosts such as Render; Compose uses the default.
    exec uvicorn app.asgi:app --host 0.0.0.0 --port "${PORT:-8000}" \
      --workers "${WEB_CONCURRENCY}" --proxy-headers --forwarded-allow-ips='*' \
      --no-server-header
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  *)
    exec "$@"
    ;;
esac
