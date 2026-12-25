"""Shuffle the wall and settle seats, dealer and winds before a deal."""
from __future__ import annotations

from typing import Dict, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from random import Random
    from ..rules.ruleset import Ruleset

from ..tiles import full_wall


class TableSetupMixin:
    """Mixin that prepares everything the engine needs to deal a hand."""

    rules: "Ruleset"
    rng: "Random"

    def _shuffled_wall(self) -> List[int]:
        """Return a new wall: draws take its last tile and replacements its first."""
        return full_wall(self.rules.include_flowers, self.rng)

    def _assign_seats_and_dealer(self) -> None:
        """Determine seat winds, seating order, and dealer selection for the round."""

        winds_cycle = ["E", "S", "W", "N"]
        preset_winds: Optional[List[str]] = getattr(self, "preset_seat_winds", None)
        if isinstance(preset_winds, list) and len(preset_winds) == self.rules.n_players:
            self.seat_winds = list(preset_winds)
        else:
            if getattr(self.rules, "randomize_seating_and_dealer", False):
                order = list(range(self.rules.n_players))
                self.rng.shuffle(order)
                winds = [None] * self.rules.n_players
                for i, pid in enumerate(order):
                    winds[pid] = winds_cycle[i]
                self.seat_winds = winds
            else:
                self.seat_winds = winds_cycle[: self.rules.n_players]

        try:
            order_map: Dict[str, int] = {w: i for i, w in enumerate(winds_cycle)}
            pairs = [(order_map.get(w, 99), pid) for pid, w in enumerate(self.seat_winds)]
            pairs.sort()
            self.seating_order = [pid for rank, pid in pairs if rank != 99]
        except Exception:
            self.seating_order = list(range(self.rules.n_players))

        preset_dealer_pid = getattr(self, "preset_dealer_pid", None)
        if isinstance(preset_dealer_pid, int) and 0 <= preset_dealer_pid < self.rules.n_players:
            self.dealer_pid = int(preset_dealer_pid)
        else:
            self.dealer_pid = self.seating_order[0] if self.seating_order else 0

        # 門風：本手開門位為東、依座次逆時針（台數表引用 wiki）；座位風位整將不變。
        preset_opener = getattr(self, "preset_opener_pid", None)
        if isinstance(preset_opener, int) and 0 <= preset_opener < self.rules.n_players:
            self.opener_pid = int(preset_opener)
        else:
            self.opener_pid = self.seating_order[0] if self.seating_order else 0
        start = self.seating_order.index(self.opener_pid)
        self.men_feng = [None] * self.rules.n_players
        order = self.seating_order
        for i in range(len(order)):
            self.men_feng[order[(start + i) % len(order)]] = winds_cycle[i]

        self.quan_feng = (
            getattr(self, "preset_quan_feng", None)
            or getattr(self, "quan_feng", "E")
            or "E"
        )
        dealer_streak = getattr(self, "preset_dealer_streak", None)
        self.dealer_streak = int(dealer_streak) if isinstance(dealer_streak, int) else 0


__all__ = ["TableSetupMixin"]
