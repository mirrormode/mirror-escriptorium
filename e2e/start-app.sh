#!/bin/sh
# Start eScriptorium for the end-to-end tests, in the background, and wait
# until it answers. Runs in the app's base image (CI) or its container (local),
# with Postgres and Redis reachable through SQL_HOST and REDIS_HOST.
#
#   e2e/start-app.sh            # from the root of the repository
#
# Needs the front built in front/dist (CI: the artifact of the build job).
# Logs go to e2e/logs/, the seeded ids to e2e/.seed.json.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
logs="$root/e2e/logs"
port=${E2E_PORT:-8000}
mkdir -p "$logs"

export DJANGO_SETTINGS_MODULE=escriptorium.e2e_settings
export CSRF_TRUSTED_ORIGINS="http://localhost:$port"

[ -f "$root/front/dist/webpack-stats.json" ] || {
  echo "front/dist is missing: build the front first (npm run production in front/)" >&2
  exit 1
}

cd "$root/app"
python manage.py migrate --no-input > "$logs/migrate.log" 2>&1 || {
  tail -30 "$logs/migrate.log" >&2
  exit 1
}
python manage.py e2e_seed --output "$root/e2e/.seed.json" > /dev/null

# one worker on every queue, a process per Playwright worker (playwright.config.ts)
celery -A escriptorium worker -l INFO -E -Ofair --prefetch-multiplier 1 -c 4 \
  -Q default,live,low-priority,gpu,jvm,intensive-inference \
  > "$logs/celery.log" 2>&1 &
echo $! > "$logs/celery.pid"

daphne --bind 0.0.0.0 --port "$port" -v 1 escriptorium.e2e_asgi:application \
  > "$logs/daphne.log" 2>&1 &
echo $! > "$logs/daphne.pid"

for _ in $(seq 60); do
  if python -c "import urllib.request; urllib.request.urlopen('http://localhost:$port/health', timeout=2)" 2>/dev/null; then
    echo "eScriptorium is up on http://localhost:$port"
    exit 0
  fi
  sleep 1
done
echo "eScriptorium did not answer on port $port within 60 s" >&2
tail -30 "$logs/daphne.log" >&2
exit 1
