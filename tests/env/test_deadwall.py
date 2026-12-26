import pytest

from domain.rules import Ruleset
from domain.tiles import Tile, flower_ids
from tests.helpers.tile_pool import TilePool
from tests.helpers.table import EditableEnv


@pytest.mark.rule(id="WALL-END")
def test_deadwall_fixed_flow():
    # 固定留 16 張：當牆剩下 16 張時，下一家無法摸牌應流局
    env = EditableEnv(
        Ruleset(include_flowers=False, dead_wall_mode="fixed", dead_wall_base=16),
        seed=1,
    )
    env.reset()
    # 將牌牆設成只剩 16 張殘牌
    env.wall = env.wall[:16]
    pid = env.turn
    t = env.players[pid].hand[0]
    env.step({"type": "DISCARD", "tile": t, "from": "hand"})
    # 三家 PASS
    env.step({"type": "PASS"})
    env.step({"type": "PASS"})
    _, rew, done, _ = env.step({"type": "PASS"})
    assert done, "三家過牌後，下一家無牌可摸，應流局"
    assert rew == [0, 0, 0, 0], "流局時四席都不增減點數"


@pytest.mark.rule(id="WALL-END")
@pytest.mark.parametrize("mode,wall_len,can_gang", [
    ("fixed", 16, False), ("fixed", 17, True),
    ("gang_plus_one", 17, False), ("gang_plus_one", 18, True),
])
def test_claimed_kong_needs_a_replacement_tile(mode, wall_len, can_gang):
    env = EditableEnv(
        Ruleset(
            include_flowers=False,
            dead_wall_mode=mode,
            dead_wall_base=16,
            randomize_seating_and_dealer=False,
        ),
        seed=2,
    )
    env.reset()
    claimer = 2  # 0 號出牌，對家 2 號有三張同牌

    pool = TilePool(include_flowers=False)
    X = Tile.B1
    env.players[0].hand = pool.take([
        Tile.W1, Tile.W2, Tile.W3, Tile.W4,
        Tile.D1, Tile.D2, Tile.D3,
        Tile.B2, Tile.B3, Tile.B4, Tile.B5, Tile.B9,
        Tile.E, Tile.S, Tile.W, Tile.N,
    ])
    env.players[0].drawn = pool.take([X])[0]
    env.players[claimer].hand = pool.take([
        X, X, X,
        Tile.W5, Tile.W6, Tile.W7, Tile.W8,
        Tile.D4, Tile.D5, Tile.D6, Tile.D7, Tile.D8,
        Tile.B2, Tile.B3,
        Tile.E, Tile.S,
    ])
    env.players[1].hand = pool.take([
        Tile.W6, Tile.W7, Tile.W8, Tile.W9,
        Tile.D9, Tile.D1, Tile.D2, Tile.D3,
        Tile.B4, Tile.B5, Tile.B6, Tile.B7,
        Tile.C, Tile.F, Tile.P, Tile.N,
    ])
    env.players[3].hand = pool.take([
        Tile.W1, Tile.W2, Tile.W3, Tile.W4,
        Tile.D4, Tile.D5, Tile.D6, Tile.D7,
        Tile.B6, Tile.B7, Tile.B8, Tile.B9,
        Tile.E, Tile.S, Tile.W, Tile.P,
    ])

    env.wall = pool.remaining()[:wall_len]
    env.step({"type": "DISCARD", "tile": int(X), "from": "drawn"})
    gang = {"type": "GANG"}
    assert (gang in env.legal_actions(pid=claimer)) == can_gang
    if can_gang:
        _, _, done, _ = env.step(gang, pid=claimer)
        assert not done
        assert env.players[claimer].drawn is not None


@pytest.mark.rule(id="WALL-END")
def test_flower_drawn_as_the_last_tile_is_kept_and_the_hand_is_drawn():
    env = EditableEnv(
        Ruleset(include_flowers=True, dead_wall_mode="fixed", dead_wall_base=16), seed=3,
    )
    env.reset()
    pid = env.turn
    nxt = env.seating_order[(env.seating_order.index(pid) + 1) % env.rules.n_players]
    flower = flower_ids()[0]
    for player in env.players:
        player.flowers = []
    tiles = [tile for tile in env.wall if tile not in flower_ids()]
    env.wall = tiles[:16] + [flower]  # The next draw pops the flower; no replacement remains.
    me = env.players[pid]
    if me.drawn is not None:
        env.step({"type": "DISCARD", "tile": me.drawn, "from": "drawn"})
    else:
        env.step({"type": "DISCARD", "tile": me.hand[0], "from": "hand"})
    while env.phase == "REACTION" and not env.done:
        env.step({"type": "PASS"})

    assert env.done and env.winner is None
    assert flower in env.players[nxt].flowers
    assert len(env.wall) == 16
