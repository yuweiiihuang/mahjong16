#!/bin/bash
# Put the game on Cloudflare. Run solo/build.sh and `wrangler login` first.
#
#   solo/cloudflare/publish.sh WORKER          publish solo/out/site
#   solo/cloudflare/publish.sh WORKER NAME     go back to a release listed by `release.py list`
#
# WORKER is the first part of the address, WORKER.ACCOUNT.workers.dev. WRANGLER names the program.
set -euo pipefail
[ $# -ge 1 ] || { sed -n 2,8p "$0"; exit 2; }
cd "$(dirname "$0")/.."
worker=$1 name=${2:-}
# One run at a time: they share out/live.
mkdir -p out/live; exec 9> out/live/lock; flock -n 9 || { echo 'Another run is not done.' >&2; exit 1; }
export WRANGLER_SEND_METRICS=false
upload() { ${WRANGLER:-wrangler} deploy -c cloudflare/wrangler.jsonc --name "$worker"; }
if [ -z "$name" ]; then
  name=$(python3 tools/release.py add)
  upload  # The new files first, while the home page still opens the old release.
  sleep 30  # They take a few seconds to reach every Cloudflare location.
fi
before=$(python3 tools/release.py list | sed -n 's/ \*$//p')
python3 tools/release.py use "$name"
if ! upload; then
  # out/live must keep saying what the site opens, or the next run would publish NAME first.
  if [ -n "$before" ]; then python3 tools/release.py use "$before"; else rm out/live/site/index.html; fi
  echo "Not published. Run again with: $0 $worker $name" >&2
  exit 1
fi
echo "The home page opens release $name."
