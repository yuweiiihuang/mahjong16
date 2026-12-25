"""Built-in advanced opponent: visible inputs only, legal choices and a verified model file."""
from copy import deepcopy
import random

import numpy as np
import pytest

from app.ai_history import ADVANCED_STRATEGY, STRATEGY_LEVELS
from app.episode import HandEpisode, observation
from bots.neural import MODEL_PATH, NeuralStrategy, encode, missing_tiles
from domain.rules.ruleset import Ruleset


@pytest.fixture(scope='module')
def bot():
    return NeuralStrategy()


def test_strategy_name_follows_the_model_file():
    assert ADVANCED_STRATEGY == MODEL_PATH.stem.replace('-', '_')
    assert STRATEGY_LEVELS[ADVANCED_STRATEGY] == 'advanced'


def test_encoding_is_relative_to_the_seat_and_rejects_unknown_actions():
    obs = HandEpisode(11).current()
    state, actions = encode(obs)
    assert state.shape == (1035,) and actions.shape == (len(obs['legal_actions']), 82)
    # Turning the whole table keeps the same view for the same player.
    turned = deepcopy(obs)
    move = {pid: (pid + 1) % 4 for pid in range(4)}
    for key in ('players', 'rivers', 'seat_winds'):
        turned[key] = [obs[key][(pid - 1) % 4] for pid in range(4)]
    turned['player'], turned['dealer'] = move[obs['player']], move[obs['dealer']]
    assert np.array_equal(encode(turned)[0], state)
    with pytest.raises(ValueError):
        encode({**obs, 'legal_actions': [{'type': 'UNKNOWN'}]})


def test_altered_model_file_is_rejected(tmp_path):
    path = tmp_path / 'model.npz'
    path.write_bytes(b'altered')
    with pytest.raises(ValueError, match='SHA-256'):
        NeuralStrategy(path)


def test_missing_tiles_counts_the_distance_to_a_win(bot):
    def count(*tiles):
        return np.bincount(tiles, minlength=34)[None]

    # Four sequences, 27 27 and 1 2: one tile short, completed by a 1-man or 4-man (0 and 3).
    hand = count(9, 10, 11, 12, 13, 14, 18, 19, 20, 21, 22, 23, 27, 27, 1, 2)
    now, after = missing_tiles(bot._tables, hand, np.array([0]))
    assert now[0] == 1
    assert np.flatnonzero(after[0] == 0).tolist() == [0, 3]
    # The same waiting pair of tiles after four exposed melds.
    now, after = missing_tiles(bot._tables, count(27, 27, 1, 2), np.array([4]))
    assert now[0] == 1
    assert np.flatnonzero(after[0] == 0).tolist() == [0, 3]
    # A full set of melds with one lone tile needs only its pair.
    now, _ = missing_tiles(bot._tables, count(5), np.array([5]))
    assert now[0] == 1


def test_recorded_choices_stay_the_same(bot):
    """A different sequence means the network, inputs or model changed: use a new name."""
    episode, picks = HandEpisode(20261), []
    while (obs := episode.current()) is not None:
        action = bot.choose(obs)
        if len(obs['legal_actions']) > 1:
            picks.append(obs['legal_actions'].index(action))
        episode.act(action)
    assert picks == [
        1, 0, 16, 10, 0, 2, 14, 9, 6, 0, 16, 2, 2, 8, 3, 0, 1, 0, 1, 1, 1, 0, 10, 0, 0, 0, 1, 6, 1,
        4, 0, 9, 0, 1, 1, 0, 0, 0, 0, 0, 7, 5, 1, 3, 2, 10, 0, 2, 0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 2,
        0, 0, 2]


@pytest.mark.parametrize('options', [
    {}, {'include_flowers': False, 'enable_flower_wins': False},
    {'allow_upstream_gang': True, 'allow_immediate_kakan_after_pong': True,
     'allow_same_tile_discard_after_chi': True, 'dead_wall_mode': 'gang_plus_one'},
], ids=['default', 'no flowers', 'relaxed calls'])
def test_plays_complete_hands_without_using_hidden_tiles(bot, options):
    for seed in range(3):
        episode, rng, step = HandEpisode(seed, Ruleset(**options)), random.Random(seed), 0
        while (obs := episode.current()) is not None:
            action = bot.choose(obs)
            step += 1
            if step % 10 == 0:
                # Redeal everything this seat cannot see.
                env, pid = deepcopy(episode.env), obs['player']
                others = [p for p in range(4) if p != pid]
                pool = [t for p in others for t in env.players[p].hand] + list(env.wall)
                rng.shuffle(pool)
                for p in others:
                    env.players[p].hand = [pool.pop() for _ in env.players[p].hand]
                env.wall = type(env.wall)(pool)
                assert bot.choose(observation(env, pid)) == action
            episode.act(action)  # Rejects anything that is not a legal candidate.
        assert sum(episode.payments()) == 0
