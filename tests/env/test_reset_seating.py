"""Tests focused on seat assignment and dealer selection logic during reset."""

from collections import Counter
from itertools import product

import pytest

from domain.rules import Ruleset
from tests.helpers.table import EditableEnv


def test_randomized_seating_changes_over_resets():
    """Randomized seating should produce multiple seat permutations and matching dealer."""
    env = EditableEnv(Ruleset(randomize_seating_and_dealer=True), seed=5)

    seen_orders = set()
    for _ in range(3):
        env.reset()
        seen_orders.add(tuple(env.seating_order))
        assert sorted(env.seating_order) == list(range(env.rules.n_players))
        expected_dealer = env.seat_winds.index("E")
        assert env.dealer_pid == expected_dealer

    assert len(seen_orders) > 1, "Randomized seating should not stay fixed across resets"


def test_preset_overrides_bypass_randomization():
    """Preset winds, dealer, and round metadata should override randomization switches."""
    rules = Ruleset(randomize_seating_and_dealer=True)
    env = EditableEnv(rules, seed=17)
    env.preset_seat_winds = ["W", "N", "E", "S"]
    env.preset_dealer_pid = 2
    env.preset_quan_feng = "S"
    env.preset_dealer_streak = 3

    env.reset()

    assert env.seat_winds == ["W", "N", "E", "S"]
    assert env.seating_order == [2, 3, 0, 1]
    assert env.dealer_pid == 2
    assert env.turn == 2
    assert env.quan_feng == "S"
    assert env.dealer_streak == 3


def test_opener_defaults_to_the_east_seat():
    env = EditableEnv(Ruleset(), seed=5)
    env.reset()
    assert env.opener_pid == env.seating_order[0]
    assert env.men_feng == env.seat_winds


def test_preset_opener_rotates_men_feng_but_not_seating():
    env = EditableEnv(Ruleset(randomize_seating_and_dealer=False), seed=1)
    env.preset_opener_pid = 2
    env.reset()
    assert env.opener_pid == 2
    assert env.men_feng == ['W', 'N', 'E', 'S']
    assert env.seat_winds == ['E', 'S', 'W', 'N']
    assert env.seating_order == [0, 1, 2, 3]


@pytest.mark.rule(id="OPEN")
@pytest.mark.parametrize("dice,opener,door_winds", [
    ([3, 4, 5], 0, ["E", "S", "W", "N"]),  # 12 ends on the player before the dealer.
    ([1, 1, 1], 3, ["S", "W", "N", "E"]),  # 3 ends opposite the dealer.
    ([1, 2, 2], 1, ["N", "E", "S", "W"]),  # 5 comes back to the dealer.
    ([6, 6, 6], 2, ["W", "N", "E", "S"]),  # 18 ends on the player after the dealer.
])
def test_dice_count_from_the_dealer_to_the_opener(dice, opener, door_winds):
    env = EditableEnv(Ruleset(randomize_seating_and_dealer=False), seed=1)
    env.preset_dealer_pid = 1
    env.preset_dice = dice
    env.reset()
    assert (env.dice, env.opener_pid, env.men_feng) == (dice, opener, door_winds)
    assert (env.dealer_pid, env.seat_winds) == (1, ["E", "S", "W", "N"])


@pytest.mark.rule(id="OPEN")
def test_dice_count_along_the_seating_order():
    env = EditableEnv(Ruleset(), seed=1)
    env.preset_seat_winds = ["E", "W", "S", "N"]
    env.preset_dealer_pid = 2
    env.preset_dice = [1, 2, 3]
    env.reset()
    assert env.seating_order == [0, 2, 1, 3]
    assert env.opener_pid == 1


@pytest.mark.rule(id="OPEN")
def test_opening_chances_of_three_dice():
    env = EditableEnv(Ruleset(randomize_seating_and_dealer=False), seed=1)
    openers = Counter()
    for dice in product(range(1, 7), repeat=3):
        env.preset_dice = list(dice)
        env.reset()
        openers[env.opener_pid] += 1
    assert openers == {0: 55, 1: 53, 2: 53, 3: 55}  # Out of 216, counted from the dealer.


@pytest.mark.parametrize("dice", [[1, 2], [0, 1, 2], [1, 2, 7], [1, 2, True], "123"])
def test_impossible_dice_are_refused(dice):
    env = EditableEnv(Ruleset(), seed=1)
    env.preset_dice = dice
    with pytest.raises(ValueError, match="骰"):
        env.reset()


def test_dice_that_point_to_another_opener_are_refused():
    env = EditableEnv(Ruleset(randomize_seating_and_dealer=False), seed=1)
    env.preset_dice, env.preset_opener_pid = [1, 2, 2], 1
    with pytest.raises(ValueError, match="開門"):
        env.reset()
