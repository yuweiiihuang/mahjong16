import pytest

from domain.rules import Ruleset
from domain.scoring.engine import compute_payments
from domain.scoring.score_types import ScoringContext, ScoringTable


@pytest.mark.parametrize("source,winner,payer,streak,tai,cap,expected", [
    ("TSUMO", 2, 2, 0, 2, None, [-140, -160, 440, -140]),
    ("RON", 2, 0, 0, 2, None, [-140, 0, 140, 0]),
    ("RON", 2, 1, 0, 2, None, [0, -160, 160, 0]),
    ("TSUMO", 2, 2, 2, 2, None, [-140, -240, 520, -140]),
    ("RON", 2, 1, 2, 2, None, [0, -240, 240, 0]),
    # Dealer's five bonus tai are already included in the winner's seven tai.
    ("TSUMO", 1, 1, 2, 7, None, [-240, 720, -240, -240]),
    ("RON", 1, 2, 2, 7, None, [0, 240, -240, 0]),
    # The cap covers the dealer's bonus on each payment, whoever is the dealer.
    ("TSUMO", 1, 1, 2, 25, 16, [-420, 1260, -420, -420]),
    ("TSUMO", 2, 2, 1, 5, 7, [-200, -240, 640, -200]),
    ("RON", 2, 1, 1, 5, 7, [0, -240, 240, 0]),
    ("RON", 2, 1, 1, 4, 7, [0, -240, 240, 0]),
    ("RON", 2, 0, 1, 7, 7, [-240, 0, 240, 0]),
    # The rulebook's examples, with the dealer in seat 1.
    ("TSUMO", 2, 2, 1, 5, None, [-200, -260, 660, -200]),
    ("RON", 2, 0, 1, 5, None, [-200, 0, 200, 0]),
])
def test_payments_apply_base_tai_and_dealer_bonus_once(
    source, winner, payer, streak, tai, cap, expected,
):
    ctx = ScoringContext(
        rules=Ruleset(tai_cap=cap), players=[], winner=winner, win_source=source,
        win_tile=None, turn_at_win=payer, wall_len=0, n_gang=0,
        table=ScoringTable(values={}, labels={}), dealer_pid=1, dealer_streak=streak,
    )
    rewards = [0] * 4
    rewards[winner] = tai
    breakdown = {pid: [] for pid in range(4)}
    breakdown[winner] = [{"key": "fixture", "points": tai}]

    payments, returned_breakdown = compute_payments(
        ctx, 100, 20, rewards=rewards, breakdown=breakdown,
    )
    assert payments == expected
    assert returned_breakdown == breakdown


def test_a_claimed_win_without_a_payer_is_refused():
    ctx = ScoringContext(
        rules=Ruleset(), players=[], winner=2, win_source="RON", win_tile=None, turn_at_win=None,
        wall_len=0, n_gang=0, table=ScoringTable(values={}, labels={}), dealer_pid=1,
    )
    with pytest.raises(ValueError, match="seat that pays"):
        compute_payments(ctx, 100, 20, rewards=[0, 0, 2, 0], breakdown={})
