from __future__ import annotations

import pytest

from domain import Mahjong16Env
from domain.rules import Ruleset
from domain.tiles import Tile
from tests.helpers.tile_pool import TilePool, move_tile_to_tail
from domain.scoring.lookup import load_scoring_assets
from domain.scoring.score_types import ScoringContext
from domain.scoring.engine import score_with_breakdown


def force_reset_env(include_flowers: bool = False) -> Mahjong16Env:
    env = Mahjong16Env(
        Ruleset(
            include_flowers=include_flowers,
            rule_profile="common",
            randomize_seating_and_dealer=False,
        ),
        seed=0,
    )
    env.reset()
    # sanitize players
    for player in env.players:
        player.hand.clear()
        player.melds.clear()
        player.river.clear()
        player.flowers.clear()
        player.drawn = None
    env.wall = TilePool(include_flowers=include_flowers).remaining()
    env.phase = "TURN"
    env.turn = 0
    env.last_discard = None
    return env


def test_angang_action_adds_concealed_kong_and_draws():
    env = force_reset_env(include_flowers=False)
    pool = TilePool(include_flowers=False)
    # P0 has 3x 1W in hand and 1W on drawn → can ANGANG
    p0 = env.players[0]
    hand_tiles = pool.take([
        Tile.W1, Tile.W1, Tile.W1,
        Tile.W2, Tile.W3, Tile.W4, Tile.W5, Tile.W6, Tile.W7, Tile.W8, Tile.W9,
        Tile.D1, Tile.D2, Tile.D3,
        Tile.B1, Tile.B2,
    ])
    p0.hand = hand_tiles
    p0.drawn = pool.take([Tile.W1])[0]
    env.wall = pool.remaining()
    move_tile_to_tail(env.wall, Tile.W9)

    # list legal actions should include ANGANG of 1W
    acts = env.legal_actions()
    assert any(a.get("type") == "ANGANG" and a.get("tile") == int(Tile.W1) for a in acts)

    # perform ANGANG
    obs, _, done, _ = env.step({"type": "ANGANG", "tile": int(Tile.W1)})
    assert not done
    # ANGANG meld present with 4x 1W; counts as concealed kong
    mtypes = [m.get("type") for m in env.players[0].melds]
    assert "ANGANG" in mtypes
    tiles = next(m.get("tiles") for m in env.players[0].melds if m.get("type") == "ANGANG")
    assert tiles == [int(Tile.W1)] * 4
    # drew a supplement tile into drawn (we filled wall with W9)
    assert env.players[0].drawn == int(Tile.W9)
    # n_gang incremented
    assert env.n_gang >= 1


def test_kakan_triggers_qiang_gang_and_ron():
    env = force_reset_env(include_flowers=False)
    pool = TilePool(include_flowers=False)
    # P0: already PONG 3D, has the 4th 3D in hand so can KAKAN
    p0 = env.players[0]
    p0.melds = [{"type": "PONG", "tiles": pool.take([Tile.D3, Tile.D3, Tile.D3])}]
    # hand: include D3 once plus fillers to 16
    p0.hand = pool.take([
        Tile.D3,
        Tile.W1, Tile.W2, Tile.W3, Tile.W4, Tile.W5, Tile.W6, Tile.W7, Tile.W8, Tile.W9,
        Tile.D1, Tile.D2, Tile.D4, Tile.D5,
        Tile.B1, Tile.B2,
    ])

    # P1: waiting on D3: W123 W456 W789 D12 D456 + pair E,E (16 tiles)
    p1 = env.players[1]
    p1.hand = pool.take([
        Tile.W1, Tile.W2, Tile.W3,
        Tile.W4, Tile.W5, Tile.W6,
        Tile.W7, Tile.W8, Tile.W9,
        Tile.D1, Tile.D2,
        Tile.D4, Tile.D5, Tile.D6,
        Tile.E, Tile.E,
    ])
    env.wall = pool.remaining()

    # P0 declares KAKAN on D3 → opens qiang_gang reaction window
    obs, _, done, _ = env.step({"type": "KAKAN", "tile": int(Tile.D3)})
    assert not done and obs.get("phase") == "REACTION" and obs.get("player") == 1
    # P1 HU (qiang gang)
    # Closest winning seat resolves immediately, including a robbed kong.
    obs, _, done, _ = env.step({"type": "HU"})
    assert done
    assert env.winner == 1 and env.win_source == "RON"
    assert getattr(env, "win_by_qiang_gang", False) is True
    # Original PONG should remain (not upgraded)
    mtypes_p0 = [m.get("type") for m in env.players[0].melds]
    assert "PONG" in mtypes_p0 and "KAKAN" not in mtypes_p0


@pytest.mark.parametrize("kind", ["ANGANG", "KAKAN"])
@pytest.mark.parametrize("use_drawn", [False, True])
@pytest.mark.parametrize("exhausted", [False, True])
def test_self_kong_requires_replacement_and_preserves_other_tiles(kind, use_drawn, exhausted):
    env = force_reset_env(include_flowers=False)
    pool = TilePool(include_flowers=False)
    player = env.players[0]
    retained = pool.take([
        Tile.W2, Tile.W3, Tile.W4, Tile.W7, Tile.W8, Tile.W9,
        Tile.D1, Tile.D2, Tile.D3, Tile.B1, Tile.B2, Tile.B3, Tile.B8,
    ])
    kong_tiles = pool.take([Tile.W6] * 4)
    if kind == "KAKAN":
        player.melds = [{"type": "PONG", "tiles": kong_tiles[:3], "from_pid": 2}]
        kong_tiles = kong_tiles[3:]
    if use_drawn:
        player.hand = retained + kong_tiles[:-1]
        player.drawn = kong_tiles[-1]
    else:
        player.hand = retained[:-1] + kong_tiles
        player.drawn = retained[-1]
    env.wall = pool.remaining()
    move_tile_to_tail(env.wall, Tile.D9)
    kong = {"type": kind, "tile": int(Tile.W6)}
    if exhausted:
        env.wall = env.wall[:env.rules.dead_wall_base]
        assert kong not in env.legal_actions()
        with pytest.raises(AssertionError):
            env.step(kong, pid=0)
        return

    env.step(kong, pid=0)
    while env.phase == "REACTION" and not env.done:
        env.step({"type": "PASS"})

    assert sorted(player.hand) == sorted(retained)
    assert player.melds == [{
        "type": kind, "tiles": [int(Tile.W6)] * 4,
        "from_pid": None if kind == "ANGANG" else 2,
    }]
    assert not env.done
    assert player.drawn == int(Tile.D9)
    env.step({"type": "DISCARD", "tile": int(Tile.D9), "from": "drawn"}, pid=0)
    assert sorted(player.hand) == sorted(retained)
    assert player.river == [int(Tile.D9)]


def test_scoring_flags_qiang_gang_and_gang_shang():
    # Build a scoring context to validate flags application without full env flow
    env = Mahjong16Env(Ruleset(include_flowers=False), seed=0)
    env.reset()
    # Winner P0 baseline setup
    pid = 0
    env.winner = pid
    env.turn = pid
    env.phase = "DONE"
    env.players[pid].melds = []
    env.players[pid].flowers = []
    env.players[pid].river = []
    # Case 1: qiang_gang (RON)
    env.win_source = "RON"
    env.win_tile = int(Tile.D3)
    env.win_by_qiang_gang = True
    # Give a trivially valid concealed 17 to avoid other scores
    env.players[pid].hand = [
        int(Tile.W1),
        int(Tile.W2),
        int(Tile.W3),
        int(Tile.W4),
        int(Tile.W5),
        int(Tile.W6),
        int(Tile.W7),
        int(Tile.W8),
        int(Tile.W9),
        int(Tile.D1),
        int(Tile.D2),
        int(Tile.D3),
        int(Tile.D4),
        int(Tile.D5),
        int(Tile.D6),
        int(Tile.E),
    ]
    env.players[pid].drawn = None
    table = load_scoring_assets(env.rules.scoring_profile, env.rules.scoring_overrides_path)
    rewards, bd = score_with_breakdown(ScoringContext.from_env(env, table))
    # expect qiang_gang contributes positive points per table
    items = [i for i in bd[pid] if i.get("key") == "qiang_gang"]
    assert items and sum(i.get("points", 0) for i in items) == table.get("qiang_gang", 1)

    # Case 2: gang_shang (TSUMO) with menqing via ANGANG only
    env.win_source = "TSUMO"
    env.win_by_qiang_gang = False
    env.win_by_gang_draw = True
    env.players[pid].melds = [{"type": "ANGANG", "tiles": [int(Tile.D7)]*4}]
    env.players[pid].hand = [
        int(Tile.W1), int(Tile.W2), int(Tile.W3),
        int(Tile.W4), int(Tile.W5), int(Tile.W6),
        int(Tile.W7), int(Tile.W8), int(Tile.W9),
        int(Tile.D1), int(Tile.D2), int(Tile.D3),
        int(Tile.E), int(Tile.E)
    ]
    env.players[pid].drawn = int(Tile.D4)
    rewards, bd = score_with_breakdown(ScoringContext.from_env(env, table))
    keys = [i.get("key") for i in bd[pid]]
    assert "gang_shang" in keys
    # 槓上自摸含自摸：不得同時加『自摸』；門清仍可加，但不可使用『門清自摸』
    assert ("menqing" in keys) and ("zimo" not in keys) and ("menqing_zimo" not in keys)


def test_claimed_kong_replacement_win_is_scored_as_gang_shang():
    env = force_reset_env(include_flowers=False)
    pool = TilePool(include_flowers=False)
    p0, p2 = env.players[0], env.players[2]
    p0.hand = pool.take([
        Tile.W5, Tile.B1, Tile.B2, Tile.B3, Tile.B4, Tile.B5, Tile.B6, Tile.B7,
        Tile.B8, Tile.B9, Tile.E, Tile.S, Tile.W, Tile.N, Tile.C, Tile.F,
    ])
    p0.drawn = pool.take([Tile.P])[0]
    # P2 holds three 5W; after the kong it waits on 6D or 9D.
    p2.hand = pool.take([
        Tile.W5, Tile.W5, Tile.W5,
        Tile.W1, Tile.W2, Tile.W3, Tile.D1, Tile.D2, Tile.D3,
        Tile.D4, Tile.D5, Tile.D6, Tile.D7, Tile.D8, Tile.E, Tile.E,
    ])
    env.wall = pool.remaining()
    move_tile_to_tail(env.wall, Tile.D9)

    env.step({"type": "DISCARD", "tile": int(Tile.W5), "from": "hand"})
    env.step({"type": "PASS"})  # P1
    _, _, done, info = env.step({"type": "GANG"})  # P2 claims the discard
    assert not done and info["resolved_claim"]["type"] == "GANG"
    assert env.players[2].drawn == int(Tile.D9)
    assert any(action["type"] == "HU" for action in env.legal_actions())
    _, _, done, _ = env.step({"type": "HU"})

    assert done and env.winner == 2 and env.win_source == "TSUMO"
    assert env.win_by_gang_draw is True
    table = load_scoring_assets(env.rules.scoring_profile, env.rules.scoring_overrides_path)
    _, breakdown = score_with_breakdown(ScoringContext.from_env(env, table))
    keys = {item["key"] for item in breakdown[2]}
    assert "gang_shang" in keys and "zimo" not in keys
    # Claiming the first discard as a kong also disqualifies 地胡 and 人胡.
    assert keys.isdisjoint({"di_hu", "ren_hu"})
