"""A requested scoring table is used as written or reported, never swapped for another."""
import json
from pathlib import Path

import pytest

from domain.scoring.lookup import load_scoring_assets

PROFILES = Path(__file__).resolve().parents[2] / "configs/scoring/profiles"


@pytest.fixture(autouse=True)
def fresh_lookup(monkeypatch):
    """Keep cached tables and a developer's own override out of these tests."""
    monkeypatch.delenv("MAHJONG16_SCORING_JSON", raising=False)
    load_scoring_assets.cache_clear()
    yield
    load_scoring_assets.cache_clear()


@pytest.mark.parametrize("path", sorted(PROFILES.glob("*.json")), ids=lambda path: path.stem)
def test_each_shipped_profile_loads_its_own_values(path: Path) -> None:
    assert load_scoring_assets(path.stem).values == json.loads(path.read_text(encoding="utf-8"))


def test_mistyped_profile_name_is_reported() -> None:
    with pytest.raises(FileNotFoundError, match="taiwan_bsae"):
        load_scoring_assets("taiwan_bsae")


@pytest.mark.parametrize("source", ["argument", "environment"])
def test_own_table_replaces_the_profile(tmp_path: Path, monkeypatch, source: str) -> None:
    path = tmp_path / "house.json"
    path.write_text('{"zimo": 7}', encoding="utf-8")
    if source == "environment":
        monkeypatch.setenv("MAHJONG16_SCORING_JSON", str(path))
    table = load_scoring_assets("taiwan_base", str(path) if source == "argument" else None)
    assert table.values == {"zimo": 7}


def test_missing_own_table_is_reported(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="house.json"):
        load_scoring_assets("taiwan_base", str(tmp_path / "house.json"))


@pytest.mark.parametrize(("content", "message"), [
    ('{"zimo": 1,}', "not valid JSON"),
    ('{"profiles": {"other": {"zimo": 1}}}', "no scoring table for profile 'taiwan_base'"),
    ('{"zimoo": 1}', "missing entries .*: zimoo"),
    ('{"zimo": "seven"}', "house.json: zimo must be a whole number .*'seven'"),
    ('{"zimo": -1}', "house.json: zimo must be a whole number"),
    ('{"zimo": 1.5}', "house.json: zimo must be a whole number"),
    ('{"dealer": 2}', "house.json: dealer must be 1"),
    ('{"taiwan_base": {"ting": 1}, "labels": {"ting": "聽牌"}}', "unknown awards: ting"),
])
def test_broken_own_table_is_reported(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "house.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_scoring_assets("taiwan_base", str(path))
