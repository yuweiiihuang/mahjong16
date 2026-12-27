# Table without a server

The rules engine, both computer opponents and the whole single-player table as one WebAssembly
file. The page in `ui/web/` is the same one the Python server uses; `solo/build.sh` turns it into
static files that need no server.

- `src/session.rs`: hand after hand, with the opponents' moves in between. It has no randomness,
  storage or browser code. `view.rs` writes what the player may see, in the server's format.
- `www/local.mjs`: answers the page's `/api` requests, deals with secure random numbers, and keeps
  the hand in play in localStorage. `www/worker.mjs` runs the engine off the page's thread.
  `www/rules.mjs` is the rules dialog, a short form of `docs/rules/`. `www/table-rules.mjs` lets the
  player choose the rules of a table before its first hand.

## Build and host

The build runs on Linux and needs the project's Python environment (`uv sync --locked`) and Rust
with the `wasm32-unknown-unknown` target.

```bash
solo/build.sh                                         # writes solo/out/site
```

Any static file host can serve `solo/out/site`, at the root of its address and over HTTPS. Have it
send `.mjs` files as JavaScript, `model.bin.gz` as it is, without `Content-Encoding`, and everything
with `Cache-Control: no-cache`, so that a reload after an update gets all the new files.

The menu's report button opens this project's GitHub Issues. Built with `solo/build.sh --report`, it
shows a form instead, and the host has to accept what the form sends:

- `POST /api/report` with a JSON body: `text` is what the player wrote, `version` the build,
  `screen` the window size, `error` the last error shown, and `log` the hand, or `null` without one.
- Any 2xx status means the report was received. The page shows its own message for the rest.

To try either build on this computer, and keep the reports it sends:

```bash
python solo/tools/trial.py solo/out/site 127.0.0.1 8790 solo/out/reports
```

Turn such a report into a record for `app.replay`:

```bash
.venv/bin/python solo/tools/open_report.py REPORT.json HAND.json
```

## Checks

Python is the reference. Run these from the repository root after `solo/build.sh --report`. The last
one needs Playwright and `trial.py` running:

```bash
(cd solo && cargo build --release)
.venv/bin/python solo/tools/table_parity.py 1 4 10    # every state, frame and settlement
node --test solo/tools/local.test.mjs                 # reloads, two tabs, damaged saves, reports
node solo/tools/play_page.mjs http://127.0.0.1:8790 SHOTS          # a real browser
```
