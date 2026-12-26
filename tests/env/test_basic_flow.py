import pytest

from domain.rules import Ruleset
from domain.tiles import N_TILES, Tile, flower_ids
from tests.helpers.table import EditableEnv

def test_reset_and_deal():
    env = EditableEnv(Ruleset(), seed=123)
    obs = env.reset()
    # 每家 16 張手牌
    for i, p in enumerate(env.players):
        assert len(p.hand) == env.rules.initial_hand
        if i == env.dealer_pid:
            assert p.drawn is not None, "莊家開局應有 drawn（一張第17張）"
        else:
            assert p.drawn is None, "閒家開局不應有 drawn"
    # 當前行動必為莊家
    assert obs["player"] == env.dealer_pid
    assert "live_public" in obs
    assert len(obs["live_public"]) == N_TILES
    assert all(value == 4 for value in obs["live_public"])
    # 合法動作應包含丟 drawn
    assert any(
        action["type"] == "DISCARD" and action.get("from") == "drawn"
        for action in obs["legal_actions"]
    )

def test_discard_then_reaction_window_and_pass_all():
    env = EditableEnv(Ruleset(), seed=123)
    obs = env.reset()
    discards = [a for a in obs["legal_actions"] if a["type"] == "DISCARD"]
    assert discards, "必須要有可丟牌的動作"
    a0 = discards[0]
    # 丟牌 -> 進入 REACTION（輪到 P1 回應）
    obs2, rew, done, info = env.step(a0)
    assert obs2["phase"] == "REACTION"
    assert obs2["player"] == 1, "丟牌後應由下家先回應"
    before_live = obs["live_public"][a0["tile"]]
    after_live = obs2["live_public"][a0["tile"]]
    assert after_live == max(0, before_live - 1)
    # 三家都 PASS -> 輪到 P1 摸到 drawn，phase 回到 TURN
    obs3, _, _, _ = env.step({"type": "PASS"})
    obs4, _, _, _ = env.step({"type": "PASS"})
    obs5, _, _, _ = env.step({"type": "PASS"})
    assert obs5["phase"] == "TURN"
    assert obs5["player"] == 1
    assert env.players[1].drawn is not None
    assert len(env.players[1].hand) == env.rules.initial_hand


def test_public_live_updates_when_claiming_open_meld():
    env = EditableEnv(Ruleset(), seed=1)
    env.reset()

    tile = Tile.W1
    filler = [
        Tile.W2,
        Tile.W3,
        Tile.W4,
        Tile.W5,
        Tile.W6,
        Tile.W7,
        Tile.W8,
        Tile.W9,
        Tile.D1,
        Tile.D2,
        Tile.D3,
        Tile.D4,
        Tile.D5,
        Tile.D6,
        Tile.D7,
        Tile.D8,
    ]

    env.turn = 0
    env.phase = "TURN"
    env.seating_order = list(range(env.rules.n_players))
    env.dealer_pid = 0
    env.players[0].hand = list(filler)
    env.players[0].drawn = tile
    env.players[0].melds = []
    env.players[0].river = []

    env.players[1].hand = [tile, tile] + filler[: env.rules.initial_hand - 2]
    env.players[1].drawn = None
    env.players[1].melds = []
    env.players[1].river = []

    obs_reaction, _, _, _ = env.step({"type": "DISCARD", "tile": tile, "from": "drawn"})
    assert obs_reaction["phase"] == "REACTION"
    assert obs_reaction["live_public"][tile] == 3
    assert obs_reaction["player"] == 1

    obs_after_pong, _, _, _ = env.step({"type": "PONG"})
    assert obs_after_pong["phase"] == "TURN"
    assert obs_after_pong["player"] == 1
    assert obs_after_pong["live_public"][tile] == 1


def test_public_live_updates_on_angang():
    env = EditableEnv(Ruleset(), seed=2)
    env.reset()

    tile = Tile.B1
    filler = [
        Tile.W2,
        Tile.W3,
        Tile.W4,
        Tile.W5,
        Tile.W6,
        Tile.W7,
        Tile.W8,
        Tile.W9,
        Tile.D1,
        Tile.D2,
        Tile.D3,
        Tile.D4,
        Tile.D5,
        Tile.D6,
        Tile.D7,
        Tile.D8,
    ]

    env.turn = 0
    env.phase = "TURN"
    env.players[0].hand = [tile, tile, tile] + filler[: env.rules.initial_hand - 3]
    env.players[0].drawn = tile
    env.players[0].melds = []
    env.players[0].river = []

    obs_after_kong, _, _, _ = env.step({"type": "ANGANG", "tile": tile})
    assert obs_after_kong["phase"] == "TURN"
    assert obs_after_kong["player"] == 0
    assert obs_after_kong["live_public"][tile] == 0


@pytest.mark.rule(id="FLOWER-WIN")
@pytest.mark.parametrize("drawer,flower_type,source", [
    (0, "ba_xian", "TSUMO"), (1, "qi_qiang_yi", "RON"),
])
def test_last_flower_ends_the_hand(drawer, flower_type, source):
    """Seat 0 holds seven flowers: it wins whether it draws the eighth or takes it from seat 1."""
    env = EditableEnv(Ruleset(randomize_seating_and_dealer=False), seed=42)
    env.reset()
    flowers = flower_ids()
    for player in env.players:
        player.flowers = []
    env.players[0].flowers = flowers[:-1]
    env.wall = [tile for tile in env.wall if tile not in flowers] + flowers[-1:]
    env.turn = (drawer - 1) % 4
    env.players[env.turn].hand = [27, 28, 29, 30] * 4
    env.players[env.turn].drawn = 31
    for player in env.players:
        if player.id != env.turn:
            player.hand, player.drawn = [32, 33] * 8, None
    env.step({"type": "DISCARD", "tile": 31, "from": "drawn"})
    while env.phase == "REACTION":
        env.step({"type": "PASS"})
    assert env.done and env.winner == 0 and env.win_source == source
    assert env.turn_at_win == drawer
    assert env.flower_win_type == flower_type
    assert env.win_tile == flowers[-1]
