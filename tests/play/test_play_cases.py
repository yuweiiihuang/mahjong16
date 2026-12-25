"""Play the hands in cases.json. The file names no language, so any engine can run it."""
import json
from pathlib import Path

import pytest

from domain import Mahjong16Env, Ruleset
from domain.tiles import tile_to_str
from tests.helpers.tile_pool import dealt_wall

CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))["cases"]
TILE_IDS = {tile_to_str(i): i for i in range(42)}


def _tiles(text):
    return [TILE_IDS[name] for name in text.split()]


def _deal(case):
    draws, replacements = _tiles(case["draws"]), _tiles(case.get("replacements", ""))
    hands = {int(seat): _tiles(hand) for seat, hand in case["hands"].items()}
    flowers = any(tile >= 34 for tile in sum(hands.values(), draws + replacements))
    wall = dealt_wall(hands, draws, replacements, flowers=flowers)

    class Arranged(Mahjong16Env):
        def _shuffled_wall(self):
            return wall

    env = Arranged(Ruleset(randomize_seating_and_dealer=False, include_flowers=flowers,
                           enable_flower_wins=flowers, **case.get("rules", {})), seed=0)
    env.reset()
    return env


def _name(action):
    tiles = action.get("use", [action["tile"]] if "tile" in action else [])
    return " ".join([action["type"], *map(tile_to_str, tiles)])


def _options(env, seat):
    return {_name(action): action for action in env.legal_actions(seat)}


def _pass(env):
    while env.pending_reactions():
        env.step({"type": "PASS"}, pid=env.pending_reactions()[0])


def _play(env, seat, name):
    if name.split()[0] in ("DISCARD", "TING", "ANGANG", "KAKAN"):
        _pass(env)
    options = _options(env, seat)
    assert name in options, f"seat {seat} may only {sorted(options)}"
    env.step(options[name], pid=seat)


def _check(env, want):
    if "over" in want:
        _pass(env)
        assert env.done
        assert want["over"] == (
            "draw" if env.winner is None else f"{env.winner} from {env.turn_at_win}")
    if "turn" in want:
        assert (env.phase, env.turn) == ("TURN", want["turn"])
    if "waiting" in want:
        assert sorted(env.pending_reactions()) == want["waiting"]
    if "seat" not in want:
        return
    seat = want["seat"]
    view, options = env._obs(seat), _options(env, seat)
    me = env.players[seat]
    for zone in ("hand", "flowers"):
        if zone in want:
            assert sorted(getattr(me, zone)) == sorted(_tiles(want[zone]))
    if "drawn" in want:
        assert me.drawn == (want["drawn"] and TILE_IDS[want["drawn"]])
    if want.get("only"):
        assert sorted(options) == sorted(want["can"])
    assert set(want.get("can", ())) <= set(options)
    assert not set(want.get("cannot", ())) & set(options)
    if "win_blocked" in want:
        assert view["win_blocked"] == want["win_blocked"]
    for owner, melds in want.get("sees", {}).items():
        assert melds == [" ".join([meld["type"], *("?" if tile is None else tile_to_str(tile)
                                                   for tile in meld["tiles"])])
                         for meld in view["melds_all"][int(owner)]]
    for name, copies in want.get("unseen", {}).items():
        assert view["live_public"][TILE_IDS[name]] == copies
    if "never_told" in want:
        assert env.players[want["never_told"]].win_blocked
        assert not view["win_blocked"]


@pytest.mark.parametrize("case", [
    pytest.param(case, id=case["id"], marks=pytest.mark.rule(id=case["rule"])) for case in CASES])
def test_hand_plays_as_the_rules_say(case):
    env = _deal(case)
    for step in case["steps"]:
        if step == "PASS":
            _pass(env)
        elif isinstance(step, list):
            _play(env, *step)
        else:
            _check(env, step)
