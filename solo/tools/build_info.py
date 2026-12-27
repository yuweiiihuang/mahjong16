"""Write what the page needs to know about this build: its version and what hand records state.

python solo/tools/build_info.py OUT.json
"""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from domain import Ruleset
from domain.gameplay.recording import FORMAT_VERSION, RULES_VERSION, engine_version
from domain.scoring.lookup import load_scoring_assets

VERSION = tomllib.loads((ROOT / 'pyproject.toml').read_text('utf-8'))['project']['version']


def record_header() -> dict:
    """The fields of a hand record that are the same for every hand of this build."""
    rules = Ruleset(randomize_seating_and_dealer=False)
    return {
        'format_version': FORMAT_VERSION, 'rules_version': RULES_VERSION,
        'engine_version': engine_version(), 'rules': asdict(rules),
        'scoring': asdict(load_scoring_assets(rules.scoring_profile,
                                              rules.scoring_overrides_path)),
        'seed': None,
    }


if __name__ == '__main__':
    Path(sys.argv[1]).write_text(json.dumps({'version': VERSION, 'record': record_header()},
                                            ensure_ascii=False), encoding='utf-8')
