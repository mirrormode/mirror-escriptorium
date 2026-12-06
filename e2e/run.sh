#!/bin/sh
# Run the end-to-end tests as the CI job does: install Node and Chromium,
# start the app (start-app.sh), run Playwright. Arguments go to
# `playwright test`, e.g. `e2e/run.sh tests/smoke.spec.ts`.
#
# Runs in the app's base image, as root (Chromium's system libraries are
# installed with apt), from the root of the repository. Node, npm and the
# browser are cached in .cache/ (the CI cache).
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
cache="$root/.cache"
node_version=24.11.1
node_dir="$cache/node-v$node_version-linux-x64"

if [ ! -x "$node_dir/bin/node" ]; then
  mkdir -p "$cache"
  # no curl in the base image
  python -c "import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])" \
    "https://nodejs.org/dist/v$node_version/node-v$node_version-linux-x64.tar.xz" "$cache/node.tar.xz"
  tar -xJf "$cache/node.tar.xz" -C "$cache"
  rm "$cache/node.tar.xz"
fi
export PATH="$node_dir/bin:$PATH"
export PLAYWRIGHT_BROWSERS_PATH="$cache/ms-playwright"

cd "$root/e2e"
npm ci --cache "$cache/npm" --prefer-offline --no-audit --no-fund
npx playwright install --with-deps chromium-headless-shell

"$root/e2e/start-app.sh"
status=0
npx playwright test "$@" || status=$?

kill "$(cat logs/daphne.pid)" "$(cat logs/celery.pid)" 2>/dev/null || true
exit $status
