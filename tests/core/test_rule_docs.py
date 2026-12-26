"""Keep rule IDs in docs/rules and the tests that mark them in step.

A rule section starts with a hidden anchor, e.g. ``<a id="QG"></a>``. Tests mark the
sections they check with ``@pytest.mark.rule(id="QG")``; the ``id=`` form lets
``pytest -m "rule(id='QG')"`` select them. Hands in ``tests/play/cases.json``
and ``tests/scoring/cases.json`` name theirs in ``rule``.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULE_ANCHOR = re.compile(r'^<a id="([A-Z][A-Z0-9-]*)"></a>$', re.MULTILINE)
RULE_MARK = re.compile(r"mark\.rule\(([^)]*)\)")
RULE_ID_ARG = re.compile(r'id="([A-Z][A-Z0-9-]*)"')


def _defined_ids() -> list[str]:
    return [rid for page in (ROOT / "docs" / "rules").glob("*.md")
            for rid in RULE_ANCHOR.findall(page.read_text(encoding="utf-8"))]


def _mark_args() -> list[str]:
    cases = [case for folder in ("play", "scoring") for case in json.loads(
        (ROOT / "tests" / folder / "cases.json").read_text(encoding="utf-8"))["cases"]]
    return [f'id="{case["rule"]}"' for case in cases] + [
        args for path in (ROOT / "tests").rglob("test_*.py")
        for args in RULE_MARK.findall(path.read_text(encoding="utf-8"))
        if args not in ('id=case["rule"]', 'id=c["rule"]')]


def _cited_ids() -> set[str]:
    return {m.group(1) for args in _mark_args() if (m := RULE_ID_ARG.fullmatch(args))}


def test_rule_ids_are_unique_and_every_rule_has_a_test():
    defined = _defined_ids()
    assert defined, "docs/rules has no rule anchors"
    assert [rid for rid, n in Counter(defined).items() if n > 1] == []
    assert sorted(set(defined) - _cited_ids()) == []


def test_tests_mark_only_existing_rule_ids():
    assert [args for args in _mark_args() if not RULE_ID_ARG.fullmatch(args)] == []
    assert sorted(_cited_ids() - set(_defined_ids())) == []
