"""Turn a report into a full, verified hand record for `python -m app.replay`.

python solo/tools/open_report.py REPORT HAND.json

REPORT is a file kept by trial.py, or the text of an issue filed by cloudflare/worker.mjs.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[2]))

from domain.gameplay.recording import private_state, replay_deal, replay_hand
from domain.rules import Ruleset
from domain.scoring import ScoringTable


def full_record(log: dict) -> dict:
    """Play the actions again to fill in the fields that `app.replay verify` checks."""
    env = replay_deal(Ruleset.from_resolved(log['rules']), log['setup'],
                      ScoringTable(**log['scoring']))
    initial = private_state(env)
    for step in log['steps']:
        env.step(dict(step['action']), pid=step['pid'])
    return {**log, 'initial_state': initial, **env.recorder.document()}


def main(source: Path, target: Path) -> None:
    text = source.read_text('utf-8')
    if not text.startswith('{'):
        # Only this heading is not indented; the player may have written anything else.
        _, heading, text = text.replace('\r', '').partition('\n回報資料：\n')
        if not heading:
            sys.exit('This report has no hand.')
    report = json.loads(text)
    for name in ('version', 'screen', 'error', 'text'):
        # Strangers write these, so nothing in them may control the terminal.
        print(''.join(c if c.isprintable() or c == '\n' else '\ufffd' for c in str(report[name])))
    if report['log'] is None:
        sys.exit('This report has no hand.')
    record = full_record(report['log'])
    replay_hand(record)
    target.write_text(json.dumps(record, ensure_ascii=False), 'utf-8')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:3]))
