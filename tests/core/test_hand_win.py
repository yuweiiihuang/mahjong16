import mahjong16_engine
import pytest

from domain.tiles import Tile


# Five chows and an east pair; existing melds replace the final chow.
CHOWS = list(range(15))
PONGS = [{"type": "PONG", "tiles": [tile] * 3} for tile in range(0, 27, 5)]


@pytest.mark.rule(id="WIN")
@pytest.mark.parametrize(
    "tiles,melds,expected",
    [
        pytest.param(CHOWS + [Tile.E] * 2, [], True, id="five-chows"),
        pytest.param(CHOWS[:-1] + [Tile.E] * 2, [], False, id="missing-tile"),
        pytest.param(CHOWS + [Tile.E, Tile.S], [], False, id="no-pair"),
        pytest.param([7, 8, 9] + list(range(12, 24)) + [Tile.E] * 2,
                     [], False, id="cross-suit-chow"),
        pytest.param(list(range(12)) + [Tile.E, Tile.S, Tile.W] + [Tile.N] * 2,
                     [], False, id="honors-are-not-a-chow"),
        *[
            pytest.param(CHOWS[:-3] + [Tile.E] * 2,
                         [{"type": kind, "tiles": [Tile.B9] * size}], True, id=kind)
            for kind, size in (("PONG", 3), ("ANGANG", 4))
        ],
        # Copies per tile are not capped: five easts split as a pong plus the pair.
        pytest.param(CHOWS[:12] + [Tile.E] * 5, [], True, id="five-honor-copies"),
        pytest.param(CHOWS[:12] + [Tile.E] * 4 + [Tile.S], [], False,
                     id="four-honors-are-not-a-meld"),
        pytest.param([Tile.S] * 2, PONGS[:5], True, id="five-open-melds-pair"),
        pytest.param([Tile.S, Tile.W], PONGS[:5], False, id="five-open-melds-no-pair"),
        pytest.param([Tile.S] * 2, PONGS[:6], False, id="six-open-melds"),
        pytest.param(CHOWS + [Tile.E, 34], [], False, id="flower-id"),
        pytest.param(CHOWS + [Tile.E] * 3, [], False, id="one-tile-too-many"),
    ],
)
def test_a_win_requires_melds_and_a_pair(tiles, melds, expected):
    assert mahjong16_engine.is_win(tiles, melds) is expected


@pytest.mark.parametrize(
    "hand,expected",
    [
        # Waits across the 萬/筒 boundary: 8 and 9 are neighbours by id, not by suit.
        pytest.param(CHOWS[:12] + [9] + [Tile.E] * 3, [9, 12], id="pair-or-edge"),
        pytest.param(CHOWS + [Tile.E], [Tile.E], id="isolated-honor-pair-wait"),
        pytest.param(CHOWS[:12] + [Tile.E] * 4, [], id="all-four-copies-in-hand"),
        pytest.param(CHOWS + [34], [], id="flower-in-hand"),
    ],
)
def test_waits_leave_out_tiles_that_the_player_holds_four_of(hand, expected):
    assert mahjong16_engine.waits(hand, []) == expected
