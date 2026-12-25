from __future__ import annotations
from typing import Any, Dict, List

import mahjong16_engine

from .score_types import ScoringContext

_WIND_FLOWER_AWARDS = ("zheng_hua", "hua_gang", "quan_feng_ke", "men_feng_ke")


def _win_kind(ctx: ScoringContext) -> str:
    if ctx.flower_win_type:
        return ctx.flower_win_type
    if ctx.win_source == "TSUMO":
        return "tsumo"
    return "rob_kong" if ctx.win_by_qiang_gang else "ron"


def score_with_breakdown(ctx: ScoringContext) -> tuple[List[int], Dict[int, List[Dict[str, Any]]]]:
    """Calculate per-player rewards and a labeled breakdown for the winner.

    The Rust engine decides which awards a hand earns; the table supplies the tai for each.
    Raises ValueError when the winner's tiles are not a winning hand.
    """
    n_players = ctx.rules.n_players
    rewards = [0] * n_players
    breakdown: Dict[int, List[Dict[str, Any]]] = {pid: [] for pid in range(n_players)}
    winner = ctx.winner
    if winner is None:
        return rewards, breakdown

    off = () if ctx.rules.enable_wind_flower_scoring else _WIND_FLOWER_AWARDS
    player = ctx.players[winner]
    reserved = ctx.rules.dead_wall_base
    if ctx.rules.dead_wall_mode == "gang_plus_one":
        reserved += ctx.n_gang
    ready = None
    if player.ting_declared_at is not None:
        ready = (player.ting_from_deal, player.ting_declared_at, player.ting_declared_calls)
    items = mahjong16_engine.score_hand(
        [0 if key in off else ctx.table.get(key) for key in mahjong16_engine.AWARDS],
        win=_win_kind(ctx),
        hand=player.hand,
        tile=None if ctx.flower_win_type else ctx.win_tile,
        melds=[(meld.type, meld.tiles) for meld in player.melds],
        flowers=player.flowers,
        round_wind=ctx.quan_feng,
        seat_wind=ctx.seat_winds[winner],
        dealer_streak=ctx.dealer_streak if winner == ctx.dealer_pid else None,
        supplement=ctx.win_by_gang_draw,
        last_tile=ctx.wall_len == reserved,
        discards=ctx.discard_count,
        own_discards=len(player.river),
        calls=sum(len(p.melds) for p in ctx.players),
        from_dealer=ctx.turn_at_win == ctx.dealer_pid,
        ready=ready,
    )
    breakdown[winner] = [
        {"key": key, "label": ctx.table.labels.get(key, key),
         "base": base, "count": count, "points": base * count}
        for key, base, count in items
    ]
    rewards[winner] = sum(item["points"] for item in breakdown[winner])
    return rewards, breakdown


def compute_payments(
    ctx: ScoringContext,
    base_points: int,
    tai_points: int,
    rewards: List[int] | None = None,
    breakdown: Dict[int, List[Dict[str, Any]]] | None = None,
) -> tuple[List[int], Dict[int, List[Dict[str, Any]]]]:
    """Return net chip movement per player under the Taiwan 16-tile payout rule."""

    if rewards is None or breakdown is None:
        rewards, breakdown = score_with_breakdown(ctx)
    else:
        rewards = list(rewards)
        breakdown = {pid: list(items) for pid, items in breakdown.items()}
    n_players = ctx.rules.n_players
    payments = [0] * n_players
    winner = ctx.winner
    if winner is None:
        return payments, breakdown

    try:
        base_points_int = int(base_points)
    except Exception:
        base_points_int = 0
    try:
        tai_points_int = int(tai_points)
    except Exception:
        tai_points_int = 0

    base_tai = int(rewards[winner]) if winner < len(rewards) else 0

    dealer_pid = getattr(ctx, "dealer_pid", None)
    try:
        dealer_streak = max(0, int(getattr(ctx, "dealer_streak", 0) or 0))
    except Exception:
        dealer_streak = 0

    dealer_bonus_for_payer = 0
    if dealer_pid is not None:
        try:
            dealer_bonus_for_payer = max(0, 2 * dealer_streak + 1)
        except Exception:
            dealer_bonus_for_payer = 0

    def extra_tai_for(opponent_pid: int) -> int:
        if dealer_pid is None:
            return 0
        if winner == dealer_pid:
            return 0
        if opponent_pid == dealer_pid:
            return dealer_bonus_for_payer
        return 0

    def payout_for(opponent_pid: int) -> int:
        total_tai = base_tai + extra_tai_for(opponent_pid)
        return base_points_int + total_tai * tai_points_int

    source = (ctx.win_source or "").upper()
    if source in ("TSUMO", "ZIMO"):
        for pid in range(n_players):
            if pid == winner:
                continue
            amount = payout_for(pid)
            payments[winner] += amount
            payments[pid] -= amount
    else:
        payer = getattr(ctx, "turn_at_win", None)
        if isinstance(payer, int) and 0 <= payer < n_players:
            amount = payout_for(payer)
            payments[winner] += amount
            payments[payer] -= amount

    return payments, breakdown
