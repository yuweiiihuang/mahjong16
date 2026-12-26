"""Facts the table has to record during play because scoring cannot see them afterwards."""
import pytest

from domain import Mahjong16Env
from domain.rules import Ruleset
from domain.scoring.engine import score_with_breakdown
from domain.scoring.lookup import load_scoring_assets
from domain.scoring.score_types import ScoringContext
from domain.tiles import Tile
from tests.helpers.tile_pool import dealt_wall

CHOWS = [Tile.W1, Tile.W2, Tile.W3, Tile.W4, Tile.W5, Tile.W6, Tile.W7, Tile.W8, Tile.W9,
         Tile.D1, Tile.D2, Tile.D3]
READY = CHOWS + [Tile.B5, Tile.B5, Tile.B7, Tile.B8]  # Waits on 6B and 9B.
SPRING = 34


def _env(monkeypatch, hands, draws, replacements=()):
    """Deal these hands by seat, seat 0 being the dealer, then draw these tiles in order."""
    wall = dealt_wall(hands, draws, replacements, flowers=True)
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


@pytest.mark.rule(id="GANG-SHANG")
@pytest.mark.parametrize("draw,replacements,expected", [
    (SPRING, [Tile.B9], True), (Tile.B9, [], False),
])
def test_self_draw_on_a_flower_replacement_is_gang_shang(
    monkeypatch, draw, replacements, expected,
):
    env = _env(monkeypatch, {0: HONORS + DULL, 1: READY}, [Tile.C, draw], replacements)
    env.step({"type": "DISCARD", "tile": int(Tile.F), "from": "hand"})
    _pass_all(env)
    env.step({"type": "HU"})
    awards = _awards(env)
    assert env.done and env.phase == "DONE"
    assert env.winner == 1 and "menqing_zimo" in awards
    assert ("gang_shang" in awards) is expected


@pytest.mark.rule(id="GANG-SHANG")
def test_flowers_replaced_in_the_deal_do_not_make_the_dealers_win_gang_shang(monkeypatch):
    env = _env(monkeypatch, {0: READY}, [SPRING], [Tile.B9])
    env.step({"type": "HU"})
    awards = _awards(env)
    assert "tian_hu" in awards and "gang_shang" not in awards


@pytest.mark.rule(id="READY")
@pytest.mark.parametrize("hand,replacement,expected", [
    pytest.param([Tile.D4, Tile.D5], Tile.P, "tian_ting", id="dealt-ready"),
    pytest.param([Tile.D4, Tile.P], Tile.D5, None, id="ready-only-after-the-replacement"),
])
def test_dealers_own_kong_keeps_tian_ting_only_when_dealt_ready(
    monkeypatch, hand, replacement, expected,
):
    dealt = CHOWS[:9] + [Tile.E] * 4 + [Tile.S] * 2 + hand
    env = _env(monkeypatch, {0: dealt[:16]}, [dealt[16]], [replacement])
    env.step({"type": "ANGANG", "tile": int(Tile.E)})
    ready = next(a for a in env.legal_actions(0) if a["type"] == "TING" and a["tile"] == Tile.P)
    env.step(ready)
    env.winner, env.win_source, env.win_tile, env.turn_at_win = 0, "RON", int(Tile.D6), 1
    assert _awards(env) & {"tian_ting", "di_ting"} == ({expected} if expected else set())


@pytest.mark.rule(id="READY")
def test_dealer_declaring_after_a_claimed_first_discard_gets_no_ready_award(monkeypatch):
    # A claimed discard leaves the river, so an empty river does not mean a first discard.
    env = _env(monkeypatch, {
        0: CHOWS + [Tile.B5, Tile.B5, Tile.B7, Tile.P], 2: [Tile.P, Tile.P, Tile.N] + DULL + HONORS[:3],
    }, [Tile.B8, Tile.W, Tile.S])
    env.step({"type": "DISCARD", "tile": int(Tile.P), "from": "hand"})
    while env.phase == "REACTION":
        seat = env.pending_reactions()[0]
        pong = next((a for a in env.legal_actions(seat) if a["type"] == "PONG"), None)
        env.step(pong or {"type": "PASS"})
    env.step({"type": "DISCARD", "tile": int(Tile.N), "from": "hand"})
    _pass_all(env)
    env.step({"type": "DISCARD", "tile": int(Tile.W), "from": "drawn"})
    _pass_all(env)
    env.step(next(a for a in env.legal_actions(0) if a["type"] == "TING" and a["tile"] == Tile.S))
    env.winner, env.win_source, env.win_tile, env.turn_at_win = 0, "RON", int(Tile.B6), 1
    assert not _awards(env) & {"tian_ting", "di_ting"}


@pytest.mark.rule(id="READY")
@pytest.mark.parametrize("hand,draw,discard,kong_first,win,expected", [
    pytest.param(READY, Tile.D9, Tile.D9, False, Tile.B9, "tian_ting", id="ready-when-dealt"),
    pytest.param(CHOWS + [Tile.B5, Tile.B5, Tile.B7, Tile.D9], Tile.B8, Tile.D9, False, Tile.B9,
                 "di_ting", id="ready-after-the-first-draw"),
    pytest.param(CHOWS + [Tile.B8] * 4, Tile.D9, Tile.B8, False, Tile.D9, "di_ting",
                 id="dealt-hand-needed-a-fifth-copy"),
    pytest.param(READY, Tile.D9, Tile.D9, True, Tile.B9, None, id="concealed-kong-came-first"),
])
def test_ready_awards_depend_on_the_deal_and_earlier_kongs(
    monkeypatch, hand, draw, discard, kong_first, win, expected,
):
    dealer = [Tile.C] * 3 + HONORS[2:] + DULL[:9]
    env = _env(monkeypatch, {0: dealer, 1: hand}, [Tile.C, draw], [Tile.P])
    if kong_first:
        env.step({"type": "ANGANG", "tile": int(Tile.C)})
    env.step({"type": "DISCARD", "tile": int(Tile.P), "from": "hand"})
    _pass_all(env)
    env.step({"type": "TING", "tile": int(discard),
              "from": "drawn" if discard == draw else "hand"})
    env.winner, env.win_source, env.win_tile, env.turn_at_win = 1, "RON", int(win), 2
    assert _awards(env) & {"tian_ting", "di_ting"} == ({expected} if expected else set())
