"""Facts the table has to record during play because scoring cannot see them afterwards."""
import pytest

from domain import Mahjong16Env
from domain.rules import Ruleset
from domain.scoring.engine import score_with_breakdown
from domain.scoring.lookup import load_scoring_assets
from domain.scoring.score_types import ScoringContext
from domain.tiles import Tile
from tests.helpers.tile_pool import TilePool

CHOWS = [Tile.W1, Tile.W2, Tile.W3, Tile.W4, Tile.W5, Tile.W6, Tile.W7, Tile.W8, Tile.W9,
         Tile.D1, Tile.D2, Tile.D3]
READY = CHOWS + [Tile.B5, Tile.B5, Tile.B7, Tile.B8]  # Waits on 6B and 9B.
SPRING = 34


def _env(monkeypatch, hands, draws):
    """Deal these hands by seat, seat 0 being the dealer, then draw these tiles in order."""
    pool = TilePool(include_flowers=True)
    hands = {seat: pool.take(hand) for seat, hand in hands.items()}
    draws = pool.take(draws)
    for seat in range(4):
        if seat not in hands:
            hands[seat] = pool.take(pool.remaining()[:16])
    dealt = [hands[seat][i] for i in range(16) for seat in range(4)]
    wall = pool.remaining() + (dealt + draws)[::-1]
    monkeypatch.setattr("domain.table.deal.full_wall", lambda *_: list(wall))
    env = Mahjong16Env(Ruleset(randomize_seating_and_dealer=False), seed=0)
    env.reset()
    return env


def _pass_all(env):
    while env.phase == "REACTION" and not env.done:
        env.step({"type": "PASS"})


def _awards(env):
    _, breakdown = score_with_breakdown(
        ScoringContext.from_env(env, load_scoring_assets("taiwan_base")))
    return {item["key"] for item in breakdown[env.winner]}


HONORS = [Tile.C, Tile.C, Tile.F, Tile.F, Tile.P, Tile.P]
DULL = [Tile.D5, Tile.D5, Tile.D7, Tile.D7, Tile.D9, Tile.D9, Tile.B1, Tile.B1, Tile.B3, Tile.B3]


@pytest.mark.parametrize("draws,expected", [([SPRING, Tile.B9], True), ([Tile.B9], False)])
def test_self_draw_on_a_flower_replacement_is_gang_shang(monkeypatch, draws, expected):
    env = _env(monkeypatch, {0: HONORS + DULL, 1: READY}, [Tile.C, *draws])
    env.step({"type": "DISCARD", "tile": int(Tile.F), "from": "hand"})
    _pass_all(env)
    env.step({"type": "HU"})
    awards = _awards(env)
    assert env.winner == 1 and "menqing_zimo" in awards
    assert ("gang_shang" in awards) is expected


def test_flowers_replaced_in_the_deal_do_not_make_the_dealers_win_gang_shang(monkeypatch):
    env = _env(monkeypatch, {0: READY}, [SPRING, Tile.B9])
    env.step({"type": "HU"})
    awards = _awards(env)
    assert "tian_hu" in awards and "gang_shang" not in awards


@pytest.mark.parametrize("hand,draw,discard,kong_first,expected", [
    pytest.param(READY, Tile.D9, Tile.D9, False, "tian_ting", id="ready-when-dealt"),
    pytest.param(CHOWS + [Tile.B5, Tile.B5, Tile.B7, Tile.D9], Tile.B8, Tile.D9, False, "di_ting",
                 id="ready-after-the-first-draw"),
    pytest.param(READY, Tile.D9, Tile.D9, True, None, id="concealed-kong-came-first"),
])
def test_ready_awards_depend_on_the_deal_and_earlier_kongs(
    monkeypatch, hand, draw, discard, kong_first, expected,
):
    dealer = [Tile.C] * 3 + HONORS[2:] + DULL[:9]
    draws = [Tile.C, Tile.P, draw] if kong_first else [Tile.C, draw]
    env = _env(monkeypatch, {0: dealer, 1: hand}, draws)
    if kong_first:
        env.step({"type": "ANGANG", "tile": int(Tile.C)})
    env.step({"type": "DISCARD", "tile": int(Tile.P), "from": "hand"})
    _pass_all(env)
    env.step({"type": "TING", "tile": int(discard),
              "from": "drawn" if discard == draw else "hand"})
    env.winner, env.win_source, env.win_tile, env.turn_at_win = 1, "RON", int(Tile.B9), 2
    assert _awards(env) & {"tian_ting", "di_ting"} == ({expected} if expected else set())
