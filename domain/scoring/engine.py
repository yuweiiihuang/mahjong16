from __future__ import annotations
from typing import Any, Dict, List

import mahjong16_engine

from .score_types import ScoringContext


def _win_kind(ctx: ScoringContext) -> str:
    if ctx.flower_win_type:
        return ctx.flower_win_type
    if ctx.win_source == "TSUMO":
        return "tsumo"
    return "rob_kong" if ctx.win_by_qiang_gang else "ron"


def score_with_breakdown(ctx: ScoringContext) -> tuple[List[int], Dict[int, List[Dict[str, Any]]]]:
    """Calculate per-player rewards and a labeled breakdown for the winner.

    The Rust engine decides which awards a hand earns. The table supplies the tai for each, unless
    the rules' `award_tai` replaces it.
    Raises ValueError when the winner's tiles are not a winning hand.
    """
    n_players = ctx.rules.n_players
    rewards = [0] * n_players
    breakdown: Dict[int, List[Dict[str, Any]]] = {pid: [] for pid in range(n_players)}
    winner = ctx.winner
    if winner is None:
        return rewards, breakdown

    player = ctx.players[winner]
    reserved = ctx.rules.dead_wall_base
    if ctx.rules.dead_wall_mode == "gang_plus_one":
        reserved += ctx.n_gang
    ready = None
    if player.ting_declared_at is not None:
        ready = (player.ting_from_deal, player.ting_declared_at, player.ting_declared_calls)
    items = mahjong16_engine.score_hand(
        mahjong16_engine.award_values(ctx.table.values, ctx.rules.award_tai,
                                      ctx.rules.enable_wind_flower_scoring),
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
    """Return net chip movement per player under the Taiwan 16-tile payout rule.

    The rules' `tai_cap` limits each payment. The breakdown keeps every award the hand earned.
    """
    if rewards is None or breakdown is None:
        rewards, breakdown = score_with_breakdown(ctx)
    if ctx.winner is None:
        return [0] * ctx.rules.n_players, breakdown
    if ctx.win_source != "TSUMO" and ctx.turn_at_win is None:
        raise ValueError("A win from another seat needs the seat that pays.")
    payments = mahjong16_engine.settle_win(
        winner=ctx.winner,
        payer=None if ctx.win_source == "TSUMO" else ctx.turn_at_win,
        dealer=ctx.dealer_pid,
        dealer_streak=ctx.dealer_streak,
        tai=rewards[ctx.winner],
        base_points=base_points,
        tai_points=tai_points,
        tai_cap=ctx.rules.tai_cap,
    )
    return payments, breakdown
