"""Set up positions by editing an environment's attributes."""
from __future__ import annotations

from copy import deepcopy

import mahjong16_engine

from domain import Mahjong16Env

FIELDS = ("wall", "turn", "phase", "done", "discard_count", "n_gang", "last_discard",
          "seating_order", "dealer_pid", "winner", "win_source", "win_tile", "turn_at_win",
          "flower_win_type", "win_by_gang_draw", "win_by_qiang_gang")


def _position(env: Mahjong16Env, state: dict) -> dict:
    """Return the engine state with the environment's attributes in place of the engine's."""
    for name in ("wall", "turn", "phase", "done", "discard_count", "n_gang", "seating_order",
                 "dealer_pid"):
        state[name] = getattr(env, name)
    state["last_discard"] = {"from": "hand", **env.last_discard} if env.last_discard else None
    if env.phase != "REACTION":
        state["responses"], state["robbing_kong"] = [None] * 4, False
    state["win"] = None if env.winner is None else {
        "winner": env.winner, "payer": env.turn_at_win if env.win_source == "RON" else None,
        "tile": env.win_tile, "flower": env.flower_win_type,
        "robbed_kong": env.win_by_qiang_gang, "supplement": env.win_by_gang_draw,
    }
    for player, seat in zip(env.players, state["players"]):
        for name in ("hand", "drawn", "flowers", "melds", "river", "win_blocked"):
            seat[name] = getattr(player, name)
        seat["melds"] = [{"from_pid": None, **meld} for meld in seat["melds"]]
        seat["river_from_drawn"] = (seat["river_from_drawn"] + [False] * len(player.river))[
            :len(player.river)]
        seat["ting"] = {
            "discards": player.ting_declared_at or 0, "calls": player.ting_declared_calls or 0,
            "from_deal": player.ting_from_deal} if player.declared_ting else None
    return state


class EditableEnv(Mahjong16Env):
    """An environment whose edited attributes become the position in play."""

    _engine = None
    _shown = None

    def _attributes(self) -> tuple:
        return (deepcopy([getattr(self, name) for name in FIELDS]), deepcopy(self.players))

    @property
    def hand(self) -> mahjong16_engine.Hand:
        if self._shown is not None and self._attributes() != self._shown:
            self._engine = mahjong16_engine.Hand.load(
                self.rules, _position(self, self._engine.state()))
            self._shown = self._attributes()
        return self._engine

    @hand.setter
    def hand(self, engine: mahjong16_engine.Hand) -> None:
        self._engine, self._shown = engine, None

    def _show(self) -> None:
        self._shown = None
        super()._show()
        self._shown = self._attributes()


def editable(env: Mahjong16Env) -> EditableEnv:
    """Let a test edit an environment that something else created."""
    if isinstance(env, EditableEnv):
        return env
    engine = env.__dict__.pop("hand")
    env.__class__ = EditableEnv
    env.hand = engine
    env._show()
    return env
