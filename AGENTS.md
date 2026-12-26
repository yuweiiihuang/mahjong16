# Repository Guidelines

## Scope & File Placement
- Keep rules and deterministic utilities in `domain/`, application entry points in `app/`, and bots in `bots/`.
- `engine/` is the Rust package that checks table rules, plays a hand from the deal to the last tile, decides which awards a winning hand earns and works out the payments. `domain/gameplay/game_env.py`, `domain/rules/ruleset.py` and `domain/scoring/` pass it the wall, the settings, the hand and the tai table. Do not keep a second copy of a rule in Python. Run `uv sync --locked` after editing it, and add a hand to `tests/scoring/cases.json` or `tests/play/cases.json` with the answer worked out from the rules.
- Maintain Python entry points for headless play from a source checkout. Use `app.episode.HandEpisode` for a single hand and `app.session.SessionService` for multi-hand sessions.
- Scripts in `scripts/` may be maintained when required by the task. Put new table options in `engine/src/rules.rs` and `domain/rules/ruleset.py`.
- Reserve `docs/` for maintained documentation. Keep generated files, local records, and other
  machine-specific output out of commits.

## Web UI Baseline
- Use the desktop table in `ui/web/` as the canonical Web UI design.
- Run through `python -m app.web --port 8000` (`app/web.py`); extend this UI without introducing another UI or an `app/web/` package that shadows the entry point.

## Environment & Validation
- Use the locked `.venv` for project tools. Run `uv sync --locked` when creating it or when dependency inputs change.
- For headless engine and Web smoke checks, run `.venv/bin/python -m pytest -q tests/bots/test_greedy_variants.py tests/app/session/test_service.py tests/web/test_web_table.py`. Read `scripts/README.md` when working on simulation or analysis tools.
- During development, run tests for the changed behavior and shared callers. Before publishing code, test, or runtime-configuration changes, run `pytest -q`; for frontend changes, also run `node --test tests/web/*.mjs`; for changes in `engine/`, also run the Rust format and lint commands in `CONTRIBUTING.md`. Reuse passing results while the tested files, dependencies, and scope remain unchanged.
- For UI layout or interaction changes, check the affected desktop and mobile layouts in a browser. Read `tests/web/README.md` for browser checks; the Node suite does not execute the drag helper or prove WebGL/touch behavior.
- For new, modified, or audited tests, use `.agents/skills/mahjong-test-audit/SKILL.md`.

## Code & Tests
- Follow PEP 8, 4-space indentation, and a 100-character line limit. Give public APIs type hints and docstrings explaining rule decisions; pass explicit context instead of relying on globals.
- Place Python tests in the corresponding `tests/` subdirectory and Web JavaScript tests in `tests/web/`. Cover new runtime behavior and changes to scoring tables or rule toggles with regression cases.
- Describe only current rules and usage in maintained docs and code comments, not what changed or was
  removed. Keep upgrade limits that still apply.
- Use deterministic fixtures and seeds passed to `Mahjong16Env`, table managers, or bots; cover success, failure, and dead-wall cases where relevant.

## Task-Specific References
- For rule or scoring behavior, read `docs/rules/README.md` and mark tests with
  `@pytest.mark.rule(id=...)` for the section they check.
- When a change alters play, scoring results or the recorded state, raise `RULES_VERSION` as
  described in `docs/release.md`; comments and refactors keep it.
- For Docker deployment, backup, or version upgrades, read `docs/docker.md`.
- Before changing the version, `CHANGELOG.md`, or publishing, read `docs/release.md`.
- For authentication changes, read `docs/pocket-id.md` for individual accounts or
  `docs/gateway.md` for shared credentials and fallback.
- For room lifecycle or multiplayer changes, read `docs/multiplayer.md`; for recording, replay, or training exports, read `docs/hand-recording.md`.
- For iPhone safe-area or landscape layout changes, see the
  [iPhone landscape checks](tests/web/README.md#iphone-橫向牌桌驗收).

## Commits & Pull Requests
- Use narrowly scoped Conventional Commits. Fill in `.github/pull_request_template.md` for
  readers who did not follow the discussion. Include test results for scoring changes.
- When a visual or interaction change benefits from a demonstration, include a screenshot, a short
  recording, or a preview that reviewers can open.

## Agent skills

### Issue tracker
Track issues and specs in GitHub Issues. Read `docs/agents/issue-tracker.md`
before tracker operations.

### Triage labels
Use the five default triage roles. Read `docs/agents/triage-labels.md`
before classifying issues.

### Domain docs
Use a single root context. Read `docs/agents/domain.md` before domain exploration.
