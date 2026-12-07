#!/bin/sh
# Run the API, nginx and the worker together; if any of them exits, stop so the host restarts us.
# nginx opens the public port only once the API answers: hosts such as Cloud Run treat an open
# port as "started" and throttle CPU afterwards. The database is migrated and filled at build
# time, so startup does not run migrations; the worker starts last so pages are served first.
set -e
cd /app/backend
uvicorn valyou.api.app:app --host 127.0.0.1 --port 8000 & api=$!
# Wait until the API has loaded game logs and models (at most 2 minutes), while the host still
# grants full startup CPU; the first visitor then gets a fast answer instead of the warm-up.
deadline=$(( $(date +%s) + 120 ))
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/warm', timeout=2)" 2>/dev/null; do
  kill -0 "$api" || exit 1
  [ "$(date +%s)" -ge "$deadline" ] && break
  sleep 0.5
done
sed "s/__PORT__/${PORT:-8080}/" /app/nginx.conf > /tmp/nginx.conf
nginx -c /tmp/nginx.conf -g 'daemon off;' & web=$!
valyou worker & worker=$!
while kill -0 "$api" && kill -0 "$worker" && kill -0 "$web"; do sleep 5; done 2>/dev/null
echo "a ValYou process exited; stopping the container" >&2
exit 1
