"""Stop a rules change that keeps the old rules version, which would resume hands wrongly."""
from copy import deepcopy

import mahjong16_engine
import pytest

from domain import Mahjong16Env, Ruleset
from domain.gameplay import recording
from scripts import fixed_hands

DATA = fixed_hands.load()
HANDS = {hand["id"]: hand for hand in DATA["hands"]}
CHANGED = ("The rules now give another result. If that is intended, raise RULES_VERSION and run "
           "`python scripts/fixed_hands.py update`; see docs/release.md.")


def test_saved_hands_match_the_current_rules_version_and_defaults():
    assert DATA["rules_version"] == recording.RULES_VERSION, CHANGED
    current = fixed_hands.defaults()
    assert DATA["rules"] == current["rules"], CHANGED
    assert DATA["scoring"]["values"] == current["scoring"]["values"], CHANGED


@pytest.mark.parametrize("name", HANDS)
def test_fixed_hand_plays_out_and_scores_as_saved(name):
    hand = HANDS[name]
    try:
        env, now = fixed_hands.replay(DATA, hand)
    except ValueError as error:
        pytest.fail(f"{CHANGED} ({error})")
    for number, (saved, step) in enumerate(zip(hand["steps"], now["steps"]), 1):
        assert step == saved, f"step {number}: {CHANGED}"
    assert now == {key: hand[key] for key in now}, CHANGED
    assert env.done, CHANGED


def test_fixed_hands_cover_the_main_play_and_scoring_paths():
    """An updated hand may stop reaching the case it was kept for."""
    found = set()
    for hand in HANDS.values():
        found |= fixed_hands.features(fixed_hands.replay(DATA, hand)[0])
        found.update(hand["rules"])
    required = {
        "DISCARD", "TING", "CHI", "PONG", "GANG", "ANGANG", "KAKAN",
        "CHI+PONG", "CHI+GANG", "HU+HU", "HU+HU+HU",
        "tsumo", "ron", "rob_kong", "ba_xian", "qi_qiang_yi", "draw",
        "dealer wins", "dealer loses", "include_flowers", "dead_wall_mode", "dead_wall_base",
        "allow_hu", "allow_upstream_gang", "allow_immediate_kakan_after_pong",
        "allow_same_tile_discard_after_chi", "allow_other_end_discard_after_chi",
        "allow_same_tile_discard_after_pong", "pass_blocks_pong", "enable_flower_wins", "enable_wind_flower_scoring",
        "allow_open_kong_draw_win", "pass_blocks_wins", "win blocked", "tai_cap", "award_tai",
        *(f"award:{key}" for key in mahjong16_engine.AWARDS),
    }
    assert required - found == set()


def test_adding_a_recorded_hand_keeps_its_result_and_refuses_web_records():
    recorder = recording.HandRecorder()
    rules = Ruleset(**{**DATA["rules"], "allow_hu": False, "dead_wall_base": 60})
    env = Mahjong16Env(rules, seed=3, recorder=recorder)
    env.reset()
    while not env.done:
        env.step(env.legal_actions()[0])
    record = recorder.document()
    data = deepcopy(DATA)
    fixed_hands.add(data, "new", "draw", record)
    added = data["hands"][-1]
    assert added["rules"] == {"allow_hu": False, "dead_wall_base": 60}
    assert added["settlement"] == record["settlement"]
    assert fixed_hands.undeclared_changes(DATA, data) == []
    with pytest.raises(ValueError, match="web table"):
        fixed_hands.add(data, "other", "", {**record, "metadata": {}})


def test_update_lets_the_bot_finish_a_hand_whose_saved_action_became_illegal():
    hand = deepcopy(HANDS["robbed-kong"])
    hand["steps"][5][1] = {"type": "GANG"}
    updated = fixed_hands.replay_with_bots(DATA, hand)
    assert updated["steps"][:5] == hand["steps"][:5]
    assert updated["steps"][5][1] != {"type": "GANG"}
    env, again = fixed_hands.replay(DATA, {**hand, **updated})
    assert env.done and again == updated


@pytest.mark.parametrize("version,edit,expected", [
    (0, None, []), (0, "result", ["heavenly-win"]), (0, "removed", ["heavenly-win"]),
    (0, "scoring", ["scoring"]), (1, "result", []), (-1, None, ["RULES_VERSION went down"]),
])
def test_edited_results_need_a_higher_version(version, edit, expected):
    current = deepcopy(DATA)
    current["rules_version"] += version
    if edit == "result":
        current["hands"][0]["settlement"]["tai"][0] += 1
    elif edit == "removed":
        del current["hands"][0]
    elif edit == "scoring":
        current["scoring"]["values"]["zimo"] += 1
    assert fixed_hands.undeclared_changes(DATA, current) == expected


@pytest.mark.parametrize("edit,expected", [
    ({"items": {"zimo": 2}}, ["A"]), ({"payments": [1]}, ["A"]), ({"why": "clearer"}, []),
    ({"tile": "2W", "items": {"zimo": 2}}, []),
])
def test_edited_scoring_answers_are_reported(edit, expected):
    case = {"id": "A", "why": "", "tile": "1W", "items": {"zimo": 1}, "payments": [0]}
    base = {"defaults": {"base": 100}, "cases": [case]}
    current = {"defaults": {"base": 100}, "cases": [{**case, **edit}, {**case, "id": "B"}]}
    assert fixed_hands.changed_cases(base, current) == expected
