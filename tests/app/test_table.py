"""TableManager keeps seating for the jang and rolls the dice for the opener each hand."""
import pytest

from app.table import TableManager
from domain import Mahjong16Env, Ruleset


def _play_hands(count, *, seed=7, dealer_wins=False):
    rules = Ruleset()
    env = Mahjong16Env(rules, seed=seed)
    manager = TableManager(rules, seed=seed)
    manager.initialize(rules.n_players)
    seen = []
    for _ in range(count):
        manager.start_hand(env)
        seen.append((env.opener_pid, list(env.men_feng), list(env.seat_winds), env.dealer_pid,
                     env.dice))
        env.done = True
        env.winner = env.dealer_pid if dealer_wins else (env.dealer_pid + 1) % 4
        env.win_source = 'RON'
        manager.finish_hand(env)
    return seen


def test_every_player_opens_within_a_jang():
    assert {opener for opener, *_ in _play_hands(32)} == {0, 1, 2, 3}


def test_seat_winds_stay_fixed_within_a_jang():
    assert len({tuple(winds) for _, _, winds, *_ in _play_hands(16)}) == 1


def test_opener_is_east_in_men_feng():
    assert all(men[opener] == 'E' for opener, men, *_ in _play_hands(16))


def test_opener_changes_while_the_dealer_repeats():
    seen = _play_hands(20, dealer_wins=True)
    assert len({dealer for *_, dealer, _ in seen}) == 1
    assert len({opener for opener, *_ in seen}) >= 2


@pytest.mark.rule(id="OPEN")
def test_each_hand_rolls_new_dice():
    rolls = [dice for *_, dice in _play_hands(32)]
    assert all(len(dice) == 3 and set(dice) <= set(range(1, 7)) for dice in rolls)
    assert len({tuple(dice) for dice in rolls}) > 16


def test_same_seed_gives_same_dice_and_openers():
    assert _play_hands(10, seed=3) == _play_hands(10, seed=3)
