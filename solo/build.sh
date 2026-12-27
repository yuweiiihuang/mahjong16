#!/bin/bash
# Build solo/out/site, the whole single-player game as static files. Needs the
# wasm32-unknown-unknown Rust target and the project's Python environment in .venv.
# --report shows the report form; the host must then accept POST /api/report.
set -euo pipefail
cd "$(dirname "$0")"
unset MAHJONG16_SCORING_JSON  # The engine has the default tai built in; build.json must say the same.
RUSTFLAGS="-C target-feature=+simd128" cargo build --release --target wasm32-unknown-unknown --lib
# Built beside the last one, which stays until this one is whole.
site=out/site.new
rm -rf $site
mkdir -p $site
cp target/wasm32-unknown-unknown/release/mahjong16_solo.wasm out/solo.wasm
[ out/model.bin -nt ../bots/models/neural-v1.npz ] && [ out/model.bin -nt tools/pack_model.py ] || ../.venv/bin/python tools/pack_model.py out/model.bin
cp -r ../ui/web/. www/local.mjs www/rules.mjs www/table-rules.mjs www/worker.mjs www/app.webmanifest out/solo.wasm $site
rm $site/access.html
gzip -9nc out/model.bin > $site/model.bin.gz
../.venv/bin/python tools/build_info.py $site/build.json
attributes="data-solo"
[ "${1:-}" != --report ] || attributes="data-solo data-report"
sed -i "0,/<html /s//<html $attributes /;s|</head>|<link rel=\"manifest\" href=\"app.webmanifest\"></head>|" $site/index.html
rm -rf out/site
mv $site out/site
