"""One table's hands, played by the Rust engine."""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING

import mahjong16_engine

from ..rules.ruleset import Ruleset
from ..table.deal import TableSetupMixin
from .game_types import Action, Observation
from .player_state import PlayerState

if TYPE_CHECKING:
    from .recording import HandRecorder


class Mahjong16Env(TableSetupMixin):
    """Set up each hand, pass choices to the Rust engine and show its state.

    `hand` decides everything. The other attributes are copies for reading, refreshed after every
    step; changing them does not change the hand in play.
    """

    def __init__(
        self, rules: Ruleset, seed: Optional[int] = None, *,
        recorder: HandRecorder | None = None,
    ):
        self.rules = rules
        self.rng = random.Random(seed)
        self.reset_rng_seed = seed
        self.recorder = recorder

    def reset(self) -> Observation:
        """Shuffle and deal the next hand."""
        self.wall = self._shuffled_wall()
        self._assign_seats_and_dealer()
        if self.recorder is not None:
            self.recorder.begin(self)
        self.hand = mahjong16_engine.Hand(
            self.rules, self.wall, self.seating_order, self.dealer_pid)
        self.players = [PlayerState(id=pid) for pid in range(self.rules.n_players)]
        self._show()
        if self.recorder is not None:
            self.recorder.initialized(self)
        return self._obs(self.turn)

    def actor(self) -> int:
        """Return the seat to move, or the nearest one that has not answered a discard."""
        pending = self.hand.pending()
        return pending[0] if pending else self.turn

    def legal_actions(self, pid: Optional[int] = None) -> List[Action]:
        """List what a seat may do now; a seat that is not asked has no actions."""
        return self.hand.legal_actions(self.actor() if pid is None else pid)

    def pending_reactions(self) -> List[int]:
        """Return unanswered seats; choices are private until the window resolves."""
        return self.hand.pending()

    def reaction_actions(self, pid: int) -> List[Action]:
        """List a seat's answers to the current discard, also after it has answered."""
        return self.hand.reactions(pid)

    def step(
        self, action: Action, pid: Optional[int] = None
    ) -> Tuple[Observation, List[int], bool, Dict[str, Any]]:
        """Apply a turn or collect one seat's reaction, in any arrival order.

        Raises:
          ValueError: When the action is not legal; the hand stays as it was.
        """
        if pid is None:
            pid = self.actor()
        recorded = self.recorder.before_step(self, action, pid) if self.recorder else None
        claim = self.hand.step(pid, action)
        self._show()
        result = (self._obs(self.actor()), [0] * self.rules.n_players, self.done,
                  {} if claim is None else {"resolved_claim": claim})
        if self.recorder is not None:
            self.recorder.after_step(self, recorded, result)
        return result

    def tiles_left(self) -> int:
        """Return how many tiles can still be drawn, leaving the dead wall."""
        return max(0, len(self.wall) - self.hand.reserved())

    def _obs(self, pid: int) -> Observation:
        return self.hand.observe(pid)

    def _show(self) -> None:
        """Copy the engine's state into the attributes that other modules read."""
        state = self.hand.state()
        for name in ("wall", "turn", "phase", "done", "discard_count", "n_gang", "last_discard"):
            setattr(self, name, state[name])
        self.reaction_responses = {
            pid: answer for pid, answer in enumerate(state["responses"]) if answer is not None}
        for player, seat in zip(self.players, state["players"]):
            player.update(seat)
        win = state["win"] or {}
        self.winner = win.get("winner")
        self.win_tile = win.get("tile")
        self.flower_win_type = win.get("flower")
        self.win_by_gang_draw = win.get("supplement", False)
        self.win_by_qiang_gang = win.get("robbed_kong", False)
        payer = win.get("payer")
        self.win_source = None if not win else "TSUMO" if payer is None else "RON"
        self.turn_at_win = self.winner if payer is None else payer
        self.winner_is_dealer = bool(win) and self.winner == self.dealer_pid


__all__ = ["Mahjong16Env"]
