"""Utilities to allocate Mahjong tiles in tests without violating copy limits."""

from __future__ import annotations

from collections import Counter
from typing import Iterable, List

from domain.tiles import N_TILES, Tile, flower_ids


class TilePool:
    """Simple multiset tracker for Mahjong tiles.

    Tests can draw explicit tiles for hands, melds, or walls while ensuring no
    tile id is used more than the four copies available in a standard set (plus
    optional single-copy flowers).
    """

    def __init__(self, include_flowers: bool = False) -> None:
        self.include_flowers = include_flowers
        self._counts: Counter[int] = Counter({tid: 4 for tid in range(N_TILES)})
        if include_flowers:
            for fid in flower_ids():
                self._counts[fid] = 1

    def take(self, tiles: Iterable[int | Tile]) -> List[int]:
        """Remove the requested tiles from the pool and return them as ints."""
        drawn = [int(t) for t in tiles]
        for tid in drawn:
            if self._counts[tid] <= 0:
                raise ValueError(f"tile {tid} exhausted while allocating test setup")
        for tid in drawn:
            self._counts[tid] -= 1
        return drawn

    def remaining(self) -> List[int]:
        """Return the remaining tiles in deterministic order for wall setup."""
        wall: List[int] = []
        for tid in range(N_TILES):
            count = self._counts[tid]
            if count > 0:
                wall.extend([tid] * count)
        if self.include_flowers:
            for fid in flower_ids():
                count = self._counts[fid]
                if count > 0:
                    wall.extend([fid] * count)
        return wall


def dealt_wall(
    hands: dict[int, Iterable[int | Tile]],
    draws: Iterable[int | Tile],
    replacements: Iterable[int | Tile] = (),
    *,
    flowers: bool = False,
) -> List[int]:
    """Arrange a full wall that deals these hands with seat 0 as dealer.

    ``draws`` start with the dealer's 17th tile. ``replacements`` come from the other end for
    flowers and kongs. Seats left out get the lowest tiles that remain.
    """
    pool = TilePool(include_flowers=flowers)
    dealt = {seat: pool.take(hand) for seat, hand in hands.items()}
    draws, replacements = pool.take(draws), pool.take(replacements)
    for seat in range(4):
        if seat not in dealt:
            dealt[seat] = pool.take(pool.remaining()[:16])
    order = [tile for start in range(0, 16, 4) for seat in range(4)
             for tile in dealt[seat][start:start + 4]]
    return replacements + pool.remaining() + (order + draws)[::-1]


def move_tile_to_front(wall: List[int], tile: int | Tile) -> None:
    """Move the given tile to the front of the wall (the next replacement)."""
    tid = int(tile)
    if not wall:
        raise ValueError("cannot move tile in an empty wall")
    try:
        idx = wall.index(tid)
    except ValueError as exc:  # pragma: no cover - guard against test setup errors where requested tile is not in wall
        raise ValueError(f"tile {tid} not present in wall") from exc
    wall[idx], wall[0] = wall[0], wall[idx]
