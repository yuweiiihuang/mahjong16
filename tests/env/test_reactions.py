from __future__ import annotations

from typing import Iterable

import pytest

from domain import Mahjong16Env
from domain.rules import Ruleset
from domain.tiles import Tile
from tests.helpers.tile_pool import TilePool
from tests.helpers.table import EditableEnv


def force_hand(env: Mahjong16Env, pid: int, tiles: Iterable[int | Tile], drawn: int | Tile | None = None) -> None:
    env.players[pid].hand = [int(tile) for tile in tiles]
    env.players[pid].drawn = int(drawn) if drawn is not None else None

def test_priority_pon_over_chi():
    # 建立環境並人工設牌：P0 丟出 5W；P1 有 3W,4W,5W 可吃，P2 有 5W,5W 可碰
    env = EditableEnv(Ruleset(include_flowers=False), seed=42)
    env.reset()
    # 清空並設定最小狀態
    for player in env.players:
        player.hand.clear()
        player.drawn = None
        player.melds.clear()
        player.river.clear()

    pool = TilePool(include_flowers=False)
    # 設定手牌（確保任一牌不超過四張）
    force_hand(env, 0, pool.take([
        Tile.W5,
        Tile.W1, Tile.W2, Tile.W3, Tile.W4, Tile.W6, Tile.W7, Tile.W8, Tile.W9,
        Tile.D1, Tile.D2, Tile.D3,
        Tile.B1, Tile.B2, Tile.B3, Tile.B4,
    ]))
    force_hand(env, 1, pool.take([
        Tile.W3, Tile.W4,
        Tile.D1, Tile.D2, Tile.D3, Tile.D4, Tile.D5, Tile.D6, Tile.D7, Tile.D8,
        Tile.B5, Tile.B6, Tile.B7, Tile.B8,
        Tile.E, Tile.S,
    ]))
    force_hand(env, 2, pool.take([
        Tile.W5, Tile.W5,
        Tile.W6, Tile.W7,
        Tile.D8, Tile.D9,
        Tile.B1, Tile.B2, Tile.B3, Tile.B4, Tile.B5, Tile.B6,
        Tile.N, Tile.W, Tile.C, Tile.F,
    ]))
    force_hand(env, 3, pool.take([
        Tile.W1, Tile.W2, Tile.W8, Tile.W9,
        Tile.D4, Tile.D5, Tile.D6, Tile.D7,
        Tile.B7, Tile.B8, Tile.B9,
        Tile.E, Tile.S, Tile.N, Tile.W,
        Tile.P,
    ]))
    env.wall = pool.remaining()
    env.phase = "TURN"
    env.turn = 0
    env.last_discard = None
    # P0 模擬丟 5W
    obs, _, _, _ = env.step({"type": "DISCARD", "tile": int(Tile.W5), "from": "hand"})
    # P1 選吃後等待可碰的 P2；P2 選碰後，不再等不能改變結果的 P3。
    # P1 選 CHI（3W,4W）
    obs, _, _, _ = env.step({"type": "CHI", "use": [int(Tile.W3), int(Tile.W4)]})
    # P2 宣告 PONG
    obs, _, _, _ = env.step({"type": "PONG"})
    # 結算應選擇 PONG 優先於 CHI，故輪到 P2，且 P2 手上應移除兩張 5W 並新增明刻
    assert env.turn == 2
    melds = env.players[2].melds
    assert any(m.get("type") == "PONG" for m in melds), "應形成明刻（PONG）"


def _chi_lock_env(seat1_hand: list[Tile]) -> Mahjong16Env:
    """Seat 1 holds four pongs plus ``seat1_hand``; seat 0 has just discarded 3W."""
    env = EditableEnv(Ruleset(include_flowers=False), seed=42)
    env.reset()
    for player in env.players:
        player.hand.clear()
        player.drawn = None
        player.melds.clear()
        player.river.clear()
    pool = TilePool(include_flowers=False)
    env.players[1].melds = [
        {"type": "PONG", "tiles": pool.take([t] * 3), "from_pid": 3}
        for t in (Tile.E, Tile.S, Tile.W, Tile.N)
    ]
    force_hand(env, 1, pool.take(seat1_hand))
    force_hand(env, 0, pool.take([
        Tile.W3, Tile.D1, Tile.D2, Tile.D3, Tile.D4, Tile.D5, Tile.D6, Tile.D7, Tile.D8, Tile.D9,
        Tile.B1, Tile.B2, Tile.B3, Tile.B4, Tile.B5, Tile.B6,
    ]))
    force_hand(env, 2, pool.take([
        Tile.B7, Tile.B8, Tile.B9, Tile.C, Tile.C, Tile.F, Tile.F, Tile.P, Tile.P,
        Tile.W7, Tile.W8, Tile.W9, Tile.D9, Tile.D8, Tile.D7, Tile.B1,
    ]))
    force_hand(env, 3, pool.take([
        Tile.B2, Tile.B3, Tile.B4, Tile.B5, Tile.B6, Tile.W6, Tile.W6, Tile.W7, Tile.W8,
        Tile.W9, Tile.D1, Tile.D2, Tile.D3, Tile.D4, Tile.D5, Tile.D6,
    ]))
    env.wall = pool.remaining()
    env.phase = "TURN"
    env.turn = 0
    env.last_discard = None
    env.step({"type": "DISCARD", "tile": int(Tile.W3), "from": "hand"})
    return env


@pytest.mark.parametrize("other", [Tile.W3, Tile.W6])
def test_chi_not_offered_when_it_leaves_no_legal_discard(other):
    env = _chi_lock_env([Tile.W3, other, Tile.W4, Tile.W5])
    actions = env.legal_actions(1)
    assert {"type": "CHI", "use": [int(Tile.W4), int(Tile.W5)]} not in actions
    assert {"type": "HU"} in actions
    assert ({"type": "PONG"} in actions) is (other == Tile.W3)


def test_chi_offered_when_another_discard_remains():
    env = _chi_lock_env([Tile.W3, Tile.W7, Tile.W4, Tile.W5])
    chi = {"type": "CHI", "use": [int(Tile.W4), int(Tile.W5)]}
    assert chi in env.legal_actions(1)
    env.step(chi)
    while env.phase == "REACTION":
        env.step({"type": "PASS"})
    assert env.turn == 1
    assert {"type": "DISCARD", "tile": int(Tile.W7), "from": "hand"} in env.legal_actions()
