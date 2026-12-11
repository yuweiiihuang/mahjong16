# Repository Guidelines

## Scope & File Placement
- Keep rules, scoring, and deterministic utilities in `domain/`, application entry points in `app/`, and bots in `bots/`.
- Maintain Python entry points for headless play from a source checkout. Use `app.episode.HandEpisode` for a single hand and `app.session.SessionService` for multi-hand sessions.
- Scripts in `scripts/` may be maintained when required by the task. Preserve historical `configs/` assets and keys consumed by `domain/scoring/lookup.py`; put new table options in `domain/rules/ruleset.py`.
- Keep execution reports, test audits, and temporary validation records in Git-ignored `logs/`,
  one folder per event named `YYYY-MM-DD-topic`, e.g. `logs/2026-12-10-project-review/`. Start
  each folder's `README.md` with `# Title`, a blank line, then `狀態：<state>（YYYY-MM-DD）`, where
  state is 進行中, 完成, 待驗證, or 已放棄 and the date is when it was last confirmed. List events with
  `head -n 3 logs/*/README.md` instead of keeping an index. Put tool output such as simulation
  CSVs, benchmarks, and builds under `logs/tools/`, and reusable local how-tos under
  `logs/guides/`. Exclude `logs/` from commits and pushes.
- Reserve `docs/` for maintained documentation and keep generated files inside the workspace.

## Web UI Baseline
- Use the desktop table in `ui/web/` as the canonical Web UI design.
- Run through `python -m app.web --port 8000` (`app/web.py`); extend this UI without introducing another UI or an `app/web/` package that shadows the entry point.
- For UI changes, let the user test locally and obtain explicit approval before pushing; reuse approval already given for the same changes.

## Environment & Validation
- Use the locked `.venv` for project tools. Run `uv sync --locked` when creating it or when dependency inputs change.
- For headless engine and Web smoke checks, run `.venv/bin/python -m pytest -q tests/bots/test_greedy_variants.py tests/app/session/test_service.py tests/web/test_web_table.py`. Read `scripts/README.md` when working on simulation or analysis tools.
- During development, run tests for the changed behavior and shared callers. Before publishing code, test, or runtime-configuration changes, run `pytest -q`; for frontend changes, also run `node --test tests/web/*.mjs`. Reuse passing results while the tested files, dependencies, and scope remain unchanged.
- For UI layout or interaction changes, check the affected desktop and mobile layouts in a browser. Read `tests/web/README.md` for browser checks; the Node suite does not execute the drag helper or prove WebGL/touch behavior.
- For new, modified, or audited tests, use `.agents/skills/mahjong-test-audit/SKILL.md`.

## Code & Tests
- Follow PEP 8, 4-space indentation, and a 100-character line limit. Give public APIs type hints and docstrings explaining rule decisions; pass explicit context instead of relying on globals.
- Place Python tests in the corresponding `tests/` subdirectory and Web JavaScript tests in `tests/web/`. Cover new runtime behavior and changes to scoring tables or rule toggles with regression cases.
- Use deterministic fixtures and seeds passed to `Mahjong16Env`, table managers, or bots; cover success, failure, and dead-wall cases where relevant.

## Task-Specific References
- For rule or scoring behavior, read `docs/rules/README.md` and mark tests with
  `@pytest.mark.rule(id=...)` for the section they check.
- For Docker deployment, backup, or rollback, read `docs/docker.md`.
- For authentication changes or cutover, read `docs/pocket-id.md` for individual accounts or
  `docs/gateway.md` for shared credentials and fallback.
- For room lifecycle or multiplayer changes, read `docs/multiplayer.md`; for recording, replay, or training exports, read `docs/hand-recording.md`.
- For iPhone safe-area or landscape layout changes, see the
  [iPhone landscape checks](tests/web/README.md#iphone-橫向牌桌驗收).

## Commits & Pull Requests
- Use narrowly scoped Conventional Commits. Describe the resulting behavior, validation, and any
  required commands or migrations in PRs. Include test results for scoring changes.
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
