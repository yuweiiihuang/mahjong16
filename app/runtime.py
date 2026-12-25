from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

from domain import Mahjong16Env
from domain.scoring.engine import compute_payments, score_with_breakdown
from domain.scoring.score_types import ScoringContext, ScoringTable
from domain.tiles import tile_sort_key

from app.episode import observation
from app.table import TableManager
from app.session.ports import (
    HandSummaryPort,
    ProgressPort,
    ScoreState,
    StepEvent,
    TableViewPort,
)
from bots import Strategy


logger = logging.getLogger(__name__)


def _is_indexable_sequence(collection: Any, index: int) -> bool:
    return (
        isinstance(collection, Sequence)
        and not isinstance(collection, (str, bytes))
        and isinstance(index, int)
        and 0 <= index < len(collection)
    )


def _coerce_sequence(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, set):
        return list(value)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return list(value)
    return []


def _resolve_player_field(player: Any, field: str) -> Any:
    if isinstance(player, dict):
        return player.get(field)
    return getattr(player, field, None)


def _extract_sorted_tiles(values: Any) -> List[int]:
    tiles = []
    for tile in _coerce_sequence(values):
        try:
            tiles.append(int(tile))
        except (TypeError, ValueError):
            continue
    return sorted(tiles, key=tile_sort_key)


def _normalize_melds(values: Any) -> List[Dict[str, Any]]:
    melds: List[Dict[str, Any]] = []
    for meld in _coerce_sequence(values):
        if isinstance(meld, dict):
            melds.append(meld)
            continue
        to_dict = getattr(meld, "to_dict", None)
        if callable(to_dict):
            try:
                meld_dict = to_dict()
            except Exception:  # pragma: no cover - defensive path
                logger.debug("Skipping meld %r because to_dict() raised an exception", meld)
                meld_dict = {}
            if isinstance(meld_dict, dict):
                melds.append(meld_dict)
                continue
        attributes = getattr(meld, "__dict__", None)
        if isinstance(attributes, dict):
            melds.append(dict(attributes))
        else:
            melds.append({})
    return melds


def _extract_winner_assets(env: Mahjong16Env, winner: int) -> Tuple[List[int], List[Dict[str, Any]], List[int]]:
    players = getattr(env, "players", None)
    if not _is_indexable_sequence(players, winner):
        return [], [], []
    player = players[winner]
    hand_tiles = _extract_sorted_tiles(_resolve_player_field(player, "hand"))
    melds = _normalize_melds(_resolve_player_field(player, "melds"))
    flowers = _extract_sorted_tiles(_resolve_player_field(player, "flowers"))
    return hand_tiles, melds, flowers


def _resolve_winds(
    seat_winds: Any,
    dealer_pid: Optional[int],
    winner: Optional[int],
) -> Tuple[Optional[Any], Optional[Any]]:
    dealer_wind = None
    winner_wind = None
    if isinstance(seat_winds, Sequence) and not isinstance(seat_winds, (str, bytes)):
        if isinstance(dealer_pid, int) and 0 <= dealer_pid < len(seat_winds):
            dealer_wind = seat_winds[dealer_pid]
        if isinstance(winner, int) and 0 <= winner < len(seat_winds):
            winner_wind = seat_winds[winner]
    return dealer_wind, winner_wind


class SessionService:
    """High level orchestration for Mahjong16 sessions."""

    def __init__(
        self,
        *,
        env: Mahjong16Env,
        table_manager: TableManager,
        strategies: Sequence[Strategy],
        scoring_assets: ScoringTable,
        hands: int = 1,
        jangs: Optional[int] = 0,
        start_points: int = 1000,
        table_view_port: Optional[TableViewPort] = None,
        hand_summary_port: Optional[HandSummaryPort] = None,
        progress_port: Optional[ProgressPort] = None,
    ) -> None:
        self.env = env
        self.table_manager = table_manager
        self.strategies = list(strategies)
        self.scoring_assets = scoring_assets
        self.n_players = self.env.rules.n_players

        self.table_manager.initialize(self.n_players)

        normalized_points = self._normalize_start_points(start_points)
        self.totals = [normalized_points for _ in range(self.n_players)]
        self.hand_delta = [0 for _ in range(self.n_players)]
        self.score_state: ScoreState = {
            "totals": self.totals,
            "deltas": self.hand_delta,
        }

        self.target_jangs = self._normalize_jangs(jangs)
        self.play_until_negative = hands == -1 and self.target_jangs is None
        if self.play_until_negative or self.target_jangs is not None:
            self.max_hands: Optional[int] = None
        else:
            self.max_hands = hands if hands > 0 else 0

        self.table_view_port = table_view_port
        self.hand_summary_port = hand_summary_port
        self.progress_port = progress_port

        self.hand_summaries: List[Dict[str, Any]] = []

        self._session_started = False
        self._session_finalized = False

    def run(self) -> List[Dict[str, Any]]:
        """Execute a complete session and return per-hand summaries."""

        self._notify_session_start()
        hand_idx = 0
        try:
            while self._has_more_hands(hand_idx):
                hand_idx += 1
                session_complete = self._play_single_hand(hand_idx)
                if session_complete or self._should_stop_after_hand():
                    break

            return self.hand_summaries
        finally:
            self._notify_session_end()

    def _has_more_hands(self, hand_idx: int) -> bool:
        return self.max_hands is None or hand_idx < self.max_hands

    def _play_single_hand(self, hand_idx: int) -> bool:
        obs = self._prepare_hand_state()
        if getattr(self.env, "done", False):
            return self._process_hand_end(hand_idx)

        self._emit_hand_start(hand_idx)
        return self._play_hand_loop(hand_idx, obs)

    def _prepare_hand_state(self) -> Dict[str, Any]:
        obs = self.table_manager.start_hand(self.env)
        self.hand_delta = [0 for _ in range(self.n_players)]
        self.score_state["deltas"] = self.hand_delta
        return obs

    def _current_jang_index(self) -> int:
        return getattr(self.table_manager.state, "jang_count", 0) + 1

    def _emit_hand_start(self, hand_idx: int) -> None:
        if self.table_view_port is None:
            return
        self.table_view_port.on_hand_start(
            hand_index=hand_idx,
            jang_index=self._current_jang_index(),
            env=self.env,
            score_state=self.score_state,
        )

    def _play_hand_loop(self, hand_idx: int, obs: Dict[str, Any]) -> bool:
        while True:
            obs, session_complete = self._resolve_actions(obs, hand_idx)
            if obs is None:
                return session_complete

            strategy = self.strategies[obs.get("player")]
            act = strategy.choose(observation(self.env, obs["player"]))
            action_type = (act.get("type") or "").upper()
            acting_pid = obs.get("player")
            discarded_tile = act.get("tile") if action_type == "DISCARD" else None

            obs, done = self._step_environment(
                act,
                action_type=action_type,
                acting_pid=acting_pid,
                discarded_tile=discarded_tile,
            )

            if done:
                return self._process_hand_end(hand_idx)

    def _resolve_actions(
        self,
        obs: Dict[str, Any],
        hand_idx: int,
    ) -> Tuple[Optional[Dict[str, Any]], bool]:
        acts_current = obs.get("legal_actions") or []
        if acts_current:
            return obs, False

        recalculated = self.env.legal_actions()
        if recalculated:
            refreshed = dict(obs)
            refreshed["legal_actions"] = recalculated
            return refreshed, False

        if getattr(self.env, "done", False):
            return None, self._process_hand_end(hand_idx)

        raise AssertionError(
            f"No legal actions available for player {obs.get('player')} in phase {obs.get('phase')}"
        )

    def _step_environment(
        self,
        act: Dict[str, Any],
        *,
        action_type: str,
        acting_pid: Optional[int],
        discarded_tile: Optional[int],
    ) -> Tuple[Dict[str, Any], bool]:
        obs, _reward, done, info = self.env.step(act)

        if self.table_view_port is not None:
            event = StepEvent(
                observation=obs,
                info=info,
                action=act,
                acting_pid=acting_pid,
                action_type=action_type,
                discarded_tile=discarded_tile,
            )
            self.table_view_port.on_step(
                event=event,
                env=self.env,
                score_state=self.score_state,
            )

        return obs, done

    def _should_stop_after_hand(self) -> bool:
        return self.play_until_negative and any(pt < 0 for pt in self.totals)

    def _process_hand_end(self, hand_idx: int) -> bool:
        ctx = ScoringContext.from_env(self.env, self.scoring_assets)
        rewards, breakdown = score_with_breakdown(ctx)
        payments_raw, _ = compute_payments(
            ctx,
            getattr(self.env.rules, "base_points", 100),
            getattr(self.env.rules, "tai_points", 20),
            rewards=rewards,
            breakdown=breakdown,
        )

        payments = [0 for _ in range(self.n_players)]
        for pid in range(self.n_players):
            raw_delta = payments_raw[pid] if pid < len(payments_raw) else 0
            try:
                delta = int(raw_delta)
            except (TypeError, ValueError):
                logger.error("Invalid payment value for player %s: %r; defaulting to 0", pid, raw_delta)
                delta = 0
            payments[pid] = delta
            self.totals[pid] += delta
            self.hand_delta[pid] = delta

        if self.table_view_port is not None:
            self.table_view_port.on_hand_scored(
                hand_index=hand_idx,
                breakdown=breakdown,
                payments=payments,
                env=self.env,
                score_state=self.score_state,
            )

        summary = self._build_summary(hand_idx, breakdown, payments, ctx)
        self.hand_summaries.append(summary)
        if self.hand_summary_port is not None:
            self.hand_summary_port.on_hand_summary(summary)

        self.table_manager.finish_hand(self.env)

        if self.progress_port is not None:
            self.progress_port.on_hand_complete(hand_idx)

        if self.target_jangs is not None:
            jang_count = getattr(self.table_manager.state, "jang_count", 0)
            if jang_count >= self.target_jangs:
                return True

        return False

    def _build_summary(
        self,
        hand_idx: int,
        breakdown: Dict[int, List[Dict[str, Any]]],
        payments: List[int],
        ctx: ScoringContext,
    ) -> Dict[str, Any]:
        winner = getattr(self.env, "winner", None)
        dealer_pid = getattr(self.env, "dealer_pid", None)
        seat_winds = getattr(self.env, "seat_winds", None)

        base_summary: Dict[str, Any] = {
            "hand_index": hand_idx,
            "jang_index": self._current_jang_index(),
            "payments": list(payments),
            "base_points": getattr(self.env.rules, "base_points", None),
            "tai_points": getattr(self.env.rules, "tai_points", None),
            "quan_feng": getattr(self.env, "quan_feng", None),
            "dealer_pid": dealer_pid,
            "totals_after_hand": list(self.totals),
            "remain_tiles": ctx.wall_len,
        }

        if winner is not None:
            win_source = (getattr(self.env, "win_source", None) or "").upper()
            ron_from = getattr(self.env, "turn_at_win", None) if win_source == "RON" else None
            win_tile = getattr(self.env, "win_tile", None)
            hand_tiles, melds, flowers = _extract_winner_assets(self.env, winner)
            dealer_wind, winner_wind = _resolve_winds(seat_winds, dealer_pid, winner)
            summary = {
                **base_summary,
                "winner": winner,
                "win_source": win_source,
                "ron_from": ron_from,
                "win_tile": win_tile,
                "hand": hand_tiles,
                "melds": melds,
                "flowers": flowers,
                "breakdown": list(breakdown.get(winner, [])),
                "dealer_wind": dealer_wind,
                "winner_wind": winner_wind,
            }
        else:
            dealer_wind, _ = _resolve_winds(seat_winds, dealer_pid, None)
            summary = {
                **base_summary,
                "winner": None,
                "result": "DRAW",
                "dealer_wind": dealer_wind,
            }

        return summary

    def _notify_session_start(self) -> None:
        if self._session_started:
            return
        self._session_started = True
        if self.table_view_port is not None:
            self.table_view_port.on_session_start(env=self.env, score_state=self.score_state)
        if self.progress_port is not None:
            self.progress_port.on_session_start(self.max_hands)

    def _notify_session_end(self) -> None:
        if self._session_finalized:
            return
        self._session_finalized = True
        if self.hand_summary_port is not None:
            self.hand_summary_port.finalize(self.hand_summaries)
        if self.table_view_port is not None:
            self.table_view_port.on_session_end(
                summaries=self.hand_summaries,
                env=self.env,
                score_state=self.score_state,
            )
        if self.progress_port is not None:
            self.progress_port.on_session_end()

    @staticmethod
    def _normalize_start_points(start_points: int) -> int:
        try:
            value = int(start_points)
        except Exception:
            value = 1000
        if value <= 0:
            value = 1
        return value

    @staticmethod
    def _normalize_jangs(jangs: Optional[int]) -> Optional[int]:
        if jangs is None:
            return None
        try:
            value = int(jangs)
        except Exception:
            return None
        if value <= 0:
            return None
        return value
