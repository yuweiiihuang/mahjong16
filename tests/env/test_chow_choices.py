"""Which pairs of tiles can claim a discard as a chow."""
import pytest

from domain import Ruleset
from domain.tiles import Tile
from tests.helpers.table import EditableEnv


@pytest.mark.rule(id="CPG-CHI")
@pytest.mark.parametrize("discard,hand,expected", [
    pytest.param(Tile.E, [Tile.W1, Tile.S, Tile.W], [], id="honour"),
    pytest.param(Tile.W1, [Tile.W2, Tile.W3, Tile.W4], [[Tile.W2, Tile.W3]], id="lowest"),
    pytest.param(Tile.B9, [Tile.B6, Tile.B7, Tile.B8], [[Tile.B7, Tile.B8]], id="highest"),
    pytest.param(Tile.W9, [Tile.W8, Tile.D1, Tile.D2], [], id="across-suits"),
    pytest.param(Tile.D5, [Tile.D3, Tile.D4, Tile.D6, Tile.D7],
                 [[Tile.D3, Tile.D4], [Tile.D4, Tile.D6], [Tile.D6, Tile.D7]], id="middle"),
])
def test_chow_choices(discard, hand, expected):
    env = EditableEnv(Ruleset(randomize_seating_and_dealer=False), seed=1)
    env.reset()
    env.players[0].drawn = int(discard)
    env.players[1].hand = [int(tile) for tile in hand] + [int(Tile.P)] * 4
    env.step({"type": "DISCARD", "tile": int(discard), "from": "drawn"})
    assert [action["use"] for action in env.legal_actions(1)
            if action["type"] == "CHI"] == expected
