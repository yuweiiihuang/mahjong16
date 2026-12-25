from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

import pytest

from domain.rules import Ruleset, load_rule_profile, ruleset

PROFILES = Path(__file__).resolve().parents[2] / "configs/rules/profiles"


@pytest.fixture
def profiles(tmp_path, monkeypatch) -> Path:
    """Point profile loading at an empty folder, away from the shipped files."""
    folder = tmp_path / "configs/rules/profiles"
    folder.mkdir(parents=True)
    monkeypatch.setattr(ruleset, "_project_root", lambda: tmp_path)
    load_rule_profile.cache_clear()
    yield folder
    load_rule_profile.cache_clear()


def test_ruleset_loads_common_profile_defaults() -> None:
    profile = load_rule_profile("common")
    assert profile["include_flowers"] is True
    assert profile["dead_wall_mode"] == "fixed"
    assert profile["dead_wall_base"] == 16
    assert profile["randomize_seating_and_dealer"] is True
    assert profile["enable_wind_flower_scoring"] is True
    assert profile["enable_flower_wins"] is True
    assert profile["scoring_overrides_path"] is None

    rules = Ruleset()
    assert rules.rule_profile == "common"
    assert rules.include_flowers is True
    assert rules.dead_wall_mode == "fixed"
    assert rules.dead_wall_base == 16
    assert rules.randomize_seating_and_dealer is True
    assert rules.enable_wind_flower_scoring is True
    assert rules.enable_flower_wins is True
    assert rules.scoring_overrides_path is None


def test_ruleset_overrides_profile_values() -> None:
    rules = Ruleset(
        include_flowers=False,
        dead_wall_mode="gang_plus_one",
        dead_wall_base=20,
        randomize_seating_and_dealer=True,
        enable_wind_flower_scoring=False,
        enable_flower_wins=False,
    )
    assert rules.include_flowers is False
    assert rules.dead_wall_mode == "gang_plus_one"
    assert rules.dead_wall_base == 20
    assert rules.randomize_seating_and_dealer is True
    assert rules.enable_wind_flower_scoring is False
    assert rules.enable_flower_wins is False


def test_copied_custom_profile_applies_with_its_comment(profiles: Path) -> None:
    custom = json.loads((PROFILES / "custom.json").read_text(encoding="utf-8"))
    assert "_comment" in custom
    custom.update(include_flowers=False, enable_flower_wins=False, dead_wall_base=20)
    (profiles / "house.json").write_text(json.dumps(custom), encoding="utf-8")

    assert "_comment" not in load_rule_profile("house")
    rules = Ruleset(rule_profile="house")
    assert rules.include_flowers is False
    assert rules.dead_wall_base == 20
    assert Ruleset(rule_profile="house", dead_wall_base=8).dead_wall_base == 8


def test_missing_profile_is_not_replaced_by_common(profiles: Path) -> None:
    (profiles / "common.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="house"):
        Ruleset(rule_profile="house")


@pytest.mark.parametrize(("content", "message"), [
    ('{"include_flowers": false,}', "not valid JSON"),
    ('{"include_flower": false}', "unknown settings: include_flower"),
    ("[]", "must be a JSON object"),
    ('{"include_flowers": "flase"}', "include_flowers must be true or false, not 'flase'"),
    ('{"enable_flower_wins": 2}', "enable_flower_wins must be true or false"),
    ('{"dead_wall_mode": "gang_plus_1"}', "dead_wall_mode must be 'fixed' or 'gang_plus_one'"),
    ('{"dead_wall_base": "十六"}', "dead_wall_base must be a whole number"),
    ('{"dead_wall_base": 16.5}', "dead_wall_base must be a whole number"),
    ('{"dead_wall_base": -1}', "dead_wall_base must be a whole number"),
    ('{"n_players": 4}', "unknown settings: n_players"),
    ('{"tai_cap": 0}', "tai_cap must be a whole number from 1"),
    ('{"award_tai": {"ping": 3}}', "award_tai has unknown awards: ping"),
    ('{"award_tai": {"ping_hu": "三"}}', "award_tai: ping_hu must be a whole number"),
    ('{"award_tai": {"dealer": 2}}', "award_tai: dealer must be 1"),
    ('{"include_flowers": false, "enable_flower_wins": true}', "there are no flowers"),
])
def test_broken_profile_is_reported(profiles: Path, content: str, message: str) -> None:
    (profiles / "house.json").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        Ruleset(rule_profile="house")


@pytest.mark.parametrize("settings", [
    {"randomize_seating_and_dealer": "maybe"},
    {"enable_wind_flower_scoring": []},
    {"dead_wall_mode": "none"},
    {"dead_wall_base": True},
    {"dead_wall_base": 80},
    {"dead_wall_base": 72, "include_flowers": False},
    {"n_players": 3},
    {"allow_chi": "maybe"},
    {"base_points": -100},
    {"tai_points": 20.5},
    {"tai_cap": "many"},
    {"enable_flower_wins": True, "include_flowers": False},
    {"enable_flower_wins": True, "rule_profile": "no_flowers"},
])
def test_unusable_argument_is_reported(settings: dict) -> None:
    with pytest.raises(ValueError, match=next(iter(settings))):
        Ruleset(**settings)


def test_written_out_values_and_nulls_keep_their_meaning(profiles: Path) -> None:
    (profiles / "house.json").write_text(json.dumps({
        "include_flowers": "off", "enable_flower_wins": 0, "enable_wind_flower_scoring": None,
        "dead_wall_mode": " Gang_Plus_One ", "dead_wall_base": "20",
    }), encoding="utf-8")
    rules = Ruleset(rule_profile="house")
    assert rules.include_flowers is False and rules.enable_flower_wins is False
    assert rules.enable_wind_flower_scoring is True
    assert (rules.dead_wall_mode, rules.dead_wall_base) == ("gang_plus_one", 20)


def test_leaving_flowers_out_turns_flower_wins_off() -> None:
    assert Ruleset(include_flowers=False).enable_flower_wins is False
    rules = Ruleset(rule_profile="no_flowers")
    assert (rules.include_flowers, rules.enable_flower_wins) == (False, False)
    assert rules.dead_wall_base == Ruleset().dead_wall_base


def test_profile_sets_claim_limits_stakes_and_tai(profiles: Path) -> None:
    house = {"allow_upstream_gang": True, "base_points": 50, "tai_cap": 16,
             "award_tai": {"ping_hu": 3}}
    (profiles / "house.json").write_text(json.dumps(house), encoding="utf-8")
    rules = Ruleset(rule_profile="house")
    assert {name: getattr(rules, name) for name in house} == house
    assert rules.allow_immediate_kakan_after_pong is False
    assert Ruleset(rule_profile="house", allow_upstream_gang=False).allow_upstream_gang is False


def test_resolved_rules_rebuild_without_the_profile(profiles: Path) -> None:
    (profiles / "common.json").write_text("{}", encoding="utf-8")
    rules = Ruleset(tai_cap=16, award_tai={"ping_hu": 3}, include_flowers=False)
    (profiles / "common.json").unlink()
    assert Ruleset.from_resolved(asdict(rules)) == rules
    with pytest.raises(ValueError, match="unusable"):
        Ruleset.from_resolved({**asdict(rules), "base_points": None})
