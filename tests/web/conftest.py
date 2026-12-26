"""Fixtures shared by Web UI tests."""
import pytest

from app.table import WINDS, TableManager


@pytest.fixture
def seats_in_order(monkeypatch):
    """Seat players 0 to 3 as East, South, West, North on new tables; East deals and opens."""
    draw = TableManager.initialize

    def initialize(manager, n_players):
        draw(manager, n_players)
        manager.state.seating_order = list(range(n_players))
        manager.state.seat_winds = WINDS[:n_players]
        manager.state.dealer_pid = manager.state.opener_pid = 0
        manager.state.dice = [1, 2, 2]

    monkeypatch.setattr(TableManager, 'initialize', initialize)
