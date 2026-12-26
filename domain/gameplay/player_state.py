"""What one seat holds, copied from the Rust engine after every step."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional


@dataclass
class PlayerState:
    """One seat's tiles and declarations. Changing them does not change the hand in play."""

    id: int
    hand: List[int] = field(default_factory=list)
    drawn: Optional[int] = None
    flowers: List[int] = field(default_factory=list)
    melds: List[Any] = field(default_factory=list)
    river: List[int] = field(default_factory=list)
    declared_ting: bool = False
    ting_declared_at: Optional[int] = None
    # Melds on the table at the declaration, concealed kongs included.
    ting_declared_calls: Optional[int] = None
    # Declared with the first discard, on a hand that was ready when dealt.
    ting_from_deal: bool = False
    # Let a win go and may not win until it draws a tile that does not win and discards.
    win_blocked: bool = False

    def update(self, state: dict[str, Any]) -> None:
        """Copy this seat's part of `Hand.state()`."""
        for name in ("hand", "drawn", "flowers", "melds", "river", "win_blocked"):
            setattr(self, name, state[name])
        ready = state["ting"] or {}
        self.declared_ting = bool(ready)
        self.ting_declared_at = ready.get("discards")
        self.ting_declared_calls = ready.get("calls")
        self.ting_from_deal = ready.get("from_deal", False)
