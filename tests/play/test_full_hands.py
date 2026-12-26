"""Whole hands keep every tile, end, and pay out what they collect."""
import random
from collections import Counter

import pytest

from domain import Mahjong16Env, Ruleset
from domain.gameplay.recording import HandRecorder
from tests.helpers.tile_pool import TilePool


@pytest.mark.parametrize("options", [
    {}, {"include_flowers": False, "enable_flower_wins": False},
    {"allow_upstream_gang": True, "allow_immediate_kakan_after_pong": True,
     "allow_same_tile_discard_after_chi": True, "allow_open_kong_draw_win": True,
     "allow_other_end_discard_after_chi": True, "allow_same_tile_discard_after_pong": True,
     "pass_blocks_pong": False, "pass_blocks_wins": False, "dead_wall_mode": "gang_plus_one"},
], ids=["default", "no flowers", "relaxed"])
def test_random_hands_keep_every_tile_and_balance_payments(options):
    rules = Ruleset(**options)
    tiles = Counter(TilePool(include_flowers=rules.include_flowers).remaining())
    for seed in range(25):
        rng = random.Random(seed)
        recorder = HandRecorder()
        env = Mahjong16Env(rules, seed=seed, recorder=recorder)
        env.reset()
        while not env.done:
            seat = rng.choice(env.pending_reactions() or [env.turn])
            env.step(rng.choice(env.legal_actions(seat)), pid=seat)
            held = Counter(env.wall)
            for player in env.players:
                held.update([*player.hand, *player.flowers, *player.river])
                held.update([player.drawn] if player.drawn is not None else [])
                held.update(tile for meld in player.melds for tile in meld["tiles"])
            if env.win_source == "RON" and not env.flower_win_type:
                held[env.win_tile] += 1  # The winning tile belongs to neither seat's zones.
            assert held == tiles
        assert sum(recorder.records[-1]["settlement"]["payments"]) == 0
