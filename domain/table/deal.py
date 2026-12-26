"""Shuffle the wall and settle seats, dealer and winds before a deal."""
from __future__ import annotations

from typing import Dict, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from random import Random
    from ..rules.ruleset import Ruleset

from ..tiles import full_wall


def roll_dice(rng: "Random") -> List[int]:
    """Roll the three dice that decide where the wall is opened."""
    return [rng.randint(1, 6) for _ in range(3)]


def opener_from_dice(dice: List[int], dealer_pid: int, seating_order: List[int]) -> int:
    """Count the dice total along the seating order, with the dealer as one."""
    if (not isinstance(dice, list) or len(dice) != 3
            or any(type(die) is not int or not 1 <= die <= 6 for die in dice)):
        raise ValueError("骰子必須是三個 1 到 6 的整數。")
    start = seating_order.index(dealer_pid)
    return seating_order[(start + sum(dice) - 1) % len(seating_order)]


class TableSetupMixin:
    """Mixin that prepares everything the engine needs to deal a hand."""

    rules: "Ruleset"
    rng: "Random"

    def _shuffled_wall(self) -> List[int]:
        """Return a new wall: draws take its last tile and replacements its first.

        The list already starts at the opening, so the dice do not change which tiles are drawn.
        On a table, the opener counts the dice total in stacks from the right end of their wall.
        The next stack holds the last tile here and the last counted stack holds the first.
        """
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
        dice = getattr(self, "preset_dice", None)
        self.dice: Optional[List[int]] = None  # 沒有擲骰的牌局為 None
        if dice is not None:
            self.opener_pid = opener_from_dice(dice, self.dealer_pid, self.seating_order)
            self.dice = list(dice)
            if preset_opener is not None and preset_opener != self.opener_pid:
                raise ValueError("骰子點數和開門者不一致。")
        elif isinstance(preset_opener, int) and 0 <= preset_opener < self.rules.n_players:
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


__all__ = ["TableSetupMixin", "opener_from_dice", "roll_dice"]
