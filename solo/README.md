# Table without a server

The rules engine, both computer opponents and the whole single-player table as one WebAssembly
file. The page in `ui/web/` is the same one the Python server uses; `solo/build.sh` turns it into
static files that need no server.

- `src/session.rs`: hand after hand, with the opponents' moves in between. It has no randomness,
  storage or browser code. `view.rs` writes what the player may see, in the server's format.
- `www/local.mjs`: answers the page's `/api` requests, deals with secure random numbers, and keeps
  the hand in play in localStorage. `www/worker.mjs` runs the engine off the page's thread.
  `www/rules.mjs` is the rules dialog, a short form of `docs/rules/`.

The build runs on Linux and needs the project's Python environment (`uv sync --locked`) and Rust
with the `wasm32-unknown-unknown` target.

```bash
solo/build.sh --report                                # solo/out/site; --report shows the form
python solo/tools/trial.py solo/out/site 127.0.0.1 8790 solo/out/reports
```

`tools/open_report.py REPORT HAND.json` turns a kept report into a record for `app.replay`.

## Hosting on Cloudflare

`cloudflare/` serves the game as static files from a Worker on the free plan. Only problem reports
and missing files run code; `cloudflare/worker.mjs` files each report as an issue in a private
repository. Needs Wrangler 4.36 or later.

```bash
solo/cloudflare/publish.sh WORKER                     # publish solo/out/site
python solo/tools/release.py list                     # releases that are still served
solo/cloudflare/publish.sh WORKER NAME                # go back to one of them
node solo/tools/check_site.mjs https://WORKER.ACCOUNT.workers.dev/
```

Each release has its own folder, kept in `solo/out/live` with at least the five before it, so browsers may
keep the files and a page left open still finds its own. Do not delete that folder. Going back in
the Cloudflare dashboard works too, but pages opened on the newer release may then miss files.

Without the secrets named in `cloudflare/wrangler.jsonc`, build without `--report`: the button then
opens the public issue page. To try the whole thing on this computer,
use a folder of its own, so that `solo/out/live` holds only what was published:

```bash
python solo/tools/release.py add solo/out/site /tmp/live && python solo/tools/release.py use NAME /tmp/live
(cd solo && wrangler dev -c cloudflare/wrangler.jsonc --assets /tmp/live/site)
```

## Checks

Python is the reference. Run these from the repository root after `solo/build.sh --report`. The last
one needs Playwright and `trial.py` running:

```bash
(cd solo && cargo build --release)
.venv/bin/python solo/tools/table_parity.py 1 1 30    # every state, frame and settlement
node --test solo/tools/local.test.mjs                 # reloads, two tabs, damaged saves, reports
node --test solo/tools/cloudflare.test.mjs            # the report receiver, without GitHub
node solo/tools/play_page.mjs http://127.0.0.1:8790 SHOTS          # a real browser
```
