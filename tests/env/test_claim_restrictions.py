"""Claim restrictions last for the intended turn and reject direct engine bypasses."""
from copy import deepcopy

import pytest

from domain.rules import Ruleset
from tests.helpers.table import EditableEnv


def claim_env(**options):
    env = EditableEnv(Ruleset(include_flowers=False, allow_hu=False,
                              randomize_seating_and_dealer=False, **options), seed=42)
    env.reset()
    for player in env.players:
        player.hand = []
        player.drawn = None
        player.melds = []
        player.river = []
    env.turn = 0
    env.phase = 'TURN'
    return env


@pytest.mark.rule(id="CPG-UPSTREAM")
@pytest.mark.parametrize('order', [[0, 1, 2, 3], [2, 0, 3, 1]])
def test_upstream_kong_is_forbidden_but_other_seats_can_kong(order):
    for offset in (1, 2, 3):
        env = claim_env()
        env.seating_order = order
        source, target = order[0], order[offset]
        env.turn = source
        env.players[source].hand = [1]
        env.players[target].hand = [1, 1, 1, 8]
        env.step({'type': 'DISCARD', 'tile': 1, 'from': 'hand'})
        actions = env.legal_actions(target)
        assert {'type': 'PONG'} in actions
        assert ({'type': 'GANG'} in actions) is (offset != 1)
        if offset == 1:
            before = deepcopy(env.players)
            with pytest.raises(ValueError):
                env.step({'type': 'GANG'})  # Default reaction actor cannot bypass the rule.
            assert env.players == before and env.reaction_responses == {}


@pytest.mark.rule(id="CPG-KAKAN")
def test_no_kong_after_a_pong_until_the_next_draw():
    env = claim_env()
    env.players[0].hand = [1]
    env.players[1].hand = [1, 1, 1, 8] + [5] * 4
    env.step({'type': 'DISCARD', 'tile': 1, 'from': 'hand'})
    env.step({'type': 'PONG'}, pid=1)
    before = deepcopy(env.players)
    kongs = [{'type': 'KAKAN', 'tile': 1}, {'type': 'ANGANG', 'tile': 5}]
    for kong in kongs:
        assert kong not in env.legal_actions(1)
        with pytest.raises(ValueError):
            env.step(kong)
    assert env.players == before
    env.step({'type': 'DISCARD', 'tile': 8, 'from': 'hand'})
    while True:
        while env.phase == 'REACTION':
            env.step({'type': 'PASS'})
        if env.turn == 1:
            break
        env.step({'type': 'DISCARD', 'tile': env.players[env.turn].drawn, 'from': 'drawn'})
    assert all(kong in env.legal_actions(1) for kong in kongs)


@pytest.mark.rule(id="CPG-CHI")
def test_chi_blocks_all_copies_for_one_discard():
    env = claim_env()
    env.players[0].hand = [2]
    env.players[1].hand = [0, 1, 2, 2, 3]
    env.step({'type': 'DISCARD', 'tile': 2, 'from': 'hand'})
    env.step({'type': 'CHI', 'use': [0, 1]}, pid=1)
    assert env._obs(1)['blocked_discards'] == [2]
    assert env._obs(0)['blocked_discards'] == []
    assert not any(a['type'] in ('DISCARD', 'TING') and a['tile'] == 2
                   for a in env.legal_actions(1))
    before = deepcopy(env.players)
    for kind in ('DISCARD', 'TING'):
        with pytest.raises(ValueError):
            env.step({'type': kind, 'tile': 2, 'from': 'hand'})
        assert env.players == before
    env.step({'type': 'DISCARD', 'tile': 3, 'from': 'hand'})
    assert env._obs(1)['blocked_discards'] == []


@pytest.mark.rule(id="CPG-CHI")
def test_chi_excludes_an_otherwise_valid_ting_discard():
    candidate = {'type': 'TING', 'tile': 2, 'from': 'hand', 'waits': [27]}
    for allowed in (False, True):
        env = claim_env(allow_same_tile_discard_after_chi=allowed)
        env.players[0].hand = [2]
        env.players[1].hand = [0, 1, 2, 3, 3, 3, 6, 6, 6, 9, 9, 9, 12, 12, 12, 27]
        env.step({'type': 'DISCARD', 'tile': 2, 'from': 'hand'})
        env.step({'type': 'CHI', 'use': [0, 1]}, pid=1)
        assert (candidate in env.legal_actions(1)) is allowed


def test_restrictions_can_be_disabled_in_the_ruleset():
    env = claim_env(allow_upstream_gang=True, allow_immediate_kakan_after_pong=True,
                    allow_same_tile_discard_after_chi=True)
    env.players[0].hand = [1]
    env.players[1].hand = [1, 1, 1, 0, 2]
    env.step({'type': 'DISCARD', 'tile': 1, 'from': 'hand'})
    assert {'type': 'GANG'} in env.legal_actions(1)
    env.step({'type': 'PONG'}, pid=1)
    assert {'type': 'KAKAN', 'tile': 1} in env.legal_actions(1)
    env = claim_env(allow_same_tile_discard_after_chi=True)
    env.players[0].hand = [2]
    env.players[1].hand = [0, 1, 2, 3]
    env.step({'type': 'DISCARD', 'tile': 2, 'from': 'hand'})
    env.step({'type': 'CHI', 'use': [0, 1]}, pid=1)
    assert {'type': 'DISCARD', 'tile': 2, 'from': 'hand'} in env.legal_actions(1)
