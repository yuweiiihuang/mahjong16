"""Score the hands in cases.json. The file names no language, so any engine can run it."""
import json
from pathlib import Path

import pytest

from domain.rules import Ruleset
from domain.scoring.engine import compute_payments, score_with_breakdown
from domain.scoring.lookup import load_scoring_assets
from domain.scoring.score_types import Meld, PlayerView, ScoringContext, ScoringTable
from domain.tiles import tile_to_str

DATA = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
TILE_IDS = {tile_to_str(i): i for i in range(42)}
TABLE = load_scoring_assets("taiwan_base")
FLOWER_WINS = {"ba_xian", "qi_qiang_yi"}


def _case(**fields):
    return {**DATA["defaults"], **fields}


def _tiles(text):
    return [TILE_IDS[name] for name in text.split()]


def _context(case, table=TABLE, **rules):
    winner, win = case["winner"], case["win"]
    players = [PlayerView(id=pid, hand=[], drawn=None, melds=[], flowers=[], river=[],
                          declared_ting=False) for pid in range(4)]
    me = players[winner]
    me.hand, me.flowers = _tiles(case["hand"]), _tiles(case["flowers"])
    for text in case["melds"]:
        kind, tiles = text.split(" ", 1)
        me.melds.append(Meld(kind, _tiles(tiles)))
    # Other seats hold the remaining calls; only their number matters.
    others = players[(winner + 1) % 4]
    others.melds = [Meld("PONG", _tiles("9W 9W 9W"))] * max(0, case["calls"] - len(me.melds))
    me.river = [0] * case["own_discards"]
    if case["ready"]:
        me.declared_ting = True
        me.ting_from_deal = case["ready"]["from_deal"]
        me.ting_declared_at = case["ready"]["discards"]
        me.ting_declared_calls = case["ready"]["calls"]
    ruleset = Ruleset(**rules)
    return ScoringContext(
        rules=ruleset, players=players, winner=winner,
        win_source="TSUMO" if win in ("tsumo", "ba_xian") else "RON",
        win_tile=None if case["tile"] is None else TILE_IDS[case["tile"]],
        turn_at_win=case["payer"],
        wall_len=ruleset.dead_wall_base + (0 if case["last_tile"] else 20), n_gang=0, table=table,
        win_by_gang_draw=case["supplement"], win_by_qiang_gang=win == "rob_kong",
        discard_count=case["discards"], quan_feng=case["round"], seat_winds=case["winds"],
        dealer_pid=case["dealer"], dealer_streak=case["streak"],
        flower_win_type=win if win in FLOWER_WINS else None,
    )


def _awards(context):
    _, breakdown = score_with_breakdown(context)
    assert [pid for pid, items in breakdown.items() if items] in ([], [context.winner])
    return {i["key"]: i["points"] for i in breakdown[context.winner] if i["key"] != "dealer"}


@pytest.mark.parametrize("case", [
    pytest.param(_case(**c), id=c["id"], marks=pytest.mark.rule(id=c["rule"]))
    for c in DATA["cases"]])
def test_case(case):
    context = _context(case, tai_cap=case.get("cap"), award_tai=case.get("tai_by_award"))
    if case.get("reject"):
        with pytest.raises(ValueError):
            score_with_breakdown(context)
        return
    payments, _ = compute_payments(context, case["base"], case["tai"])
    assert (_awards(context), payments) == (case["items"], case["payments"])


HAND = {"hand": "1W 2W 3W 4W 5W 6W 4D 5D 6D 7B 8B 9B 2B 3B 5D 5D", "tile": "4B"}


@pytest.mark.rule(id="ZH")
@pytest.mark.parametrize("wind,own", [
    ("E", {"F1", "F5"}), ("S", {"F2", "F6"}), ("W", {"F3", "F8"}), ("N", {"F4", "F7"}),
])
def test_zheng_hua_counts_only_the_flowers_of_the_winners_wind(wind, own):
    winds = {"winds": ["E", wind, "E", "E"]}
    for n in range(1, 9):
        awards = _awards(_context(_case(**HAND, **winds, flowers=f"F{n}")))
        assert awards.get("zheng_hua", 0) == (f"F{n}" in own)


def test_tables_without_wind_and_flower_scoring_keep_every_other_award():
    case = _case(hand="E E E S S S 1W 2W 3W 4W 5W 6W 7W 8W 5W 5W", tile="9W",
                 flowers="F1 F2 F3 F4")
    on = _awards(_context(case))
    off = _awards(_context(case, enable_wind_flower_scoring=False))
    assert set(on) - set(off) == {"zheng_hua", "hua_gang", "quan_feng_ke", "men_feng_ke"}
    assert off == {"menqing": 1, "hun_yi_se": 4}


@pytest.mark.rule(id="SPLIT")
@pytest.mark.parametrize("ping_hu,triplets,expected", [
    (3, 2, "ping_hu"), (2, 3, "san_an_ke"),
])
def test_one_split_supplies_either_ping_hu_or_concealed_triplets(ping_hu, triplets, expected):
    # 111222333W is three triplets or three copies of the 123W chow.
    table = ScoringTable({**TABLE.values, "ping_hu": ping_hu, "san_an_ke": triplets}, TABLE.labels)
    case = _case(hand="1W 1W 1W 2W 2W 2W 3W 3W 3W 4D 5D 6D 8D 8D 6B 7B", tile="8B")
    assert set(_awards(_context(case, table))) == {"menqing", expected}


@pytest.mark.rule(id="LAST-TILE")
def test_last_tile_follows_the_kong_reserve():
    case = _case(**HAND, win="tsumo")
    for left, expected in ((18, True), (16, False)):
        context = _context(case, dead_wall_mode="gang_plus_one")
        context.n_gang, context.wall_len = 2, left
        assert ("hai_di" in _awards(context)) is expected
