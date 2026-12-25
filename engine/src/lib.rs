//! Rules engine for Taiwanese 16-tile mahjong. It currently scores winning hands.

mod score;
mod shape;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use score::{Facts, Kind, Ready, Win, KEYS};
use shape::Counts;

fn bad(message: impl Into<String>) -> PyErr {
    PyValueError::new_err(message.into())
}

fn counts(tiles: &[u8]) -> PyResult<Counts> {
    let mut c = [0; 34];
    for &t in tiles {
        *c.get_mut(t as usize)
            .ok_or_else(|| bad("tile out of range"))? += 1;
    }
    Ok(c)
}

fn wind(name: &str) -> PyResult<u8> {
    match name {
        "E" => Ok(0),
        "S" => Ok(1),
        "W" => Ok(2),
        "N" => Ok(3),
        _ => Err(bad(format!("unknown wind {name:?}"))),
    }
}

fn meld((kind, tiles): &(String, Vec<u8>)) -> PyResult<(Kind, u8)> {
    let kind = match kind.as_str() {
        "CHI" => Kind::Chi,
        "PONG" => Kind::Pong,
        "GANG" => Kind::Gang,
        "ANGANG" => Kind::Angang,
        "KAKAN" => Kind::Kakan,
        _ => return Err(bad(format!("unknown meld {kind:?}"))),
    };
    let first = tiles
        .iter()
        .copied()
        .min()
        .ok_or_else(|| bad("empty meld"))?;
    if first >= if kind == Kind::Chi { 25 } else { 34 } {
        return Err(bad("meld tile out of range"));
    }
    Ok((kind, first))
}

/// Score one winning hand and return `(award, tai each, count)` for every award.
///
/// `values` holds the tai for each name in `AWARDS`, in that order. `hand` excludes the winning
/// tile. `dealer_streak` is None unless the winner is the dealer. `calls` counts every meld on the
/// table, concealed kongs included. `ready` describes a ready declaration: whether it came with
/// the seat's first discard on a hand that was ready when dealt, the table's discard count, and
/// the calls made before it. Raises ValueError when the tiles are not a winning hand.
#[pyfunction]
#[pyo3(signature = (values, *, win, hand, tile, melds, flowers, round_wind, seat_wind,
                    dealer_streak, supplement, last_tile, discards, own_discards, calls,
                    from_dealer, ready))]
#[allow(clippy::too_many_arguments)]
fn score_hand(
    values: Vec<i64>,
    win: &str,
    hand: Vec<u8>,
    tile: Option<u8>,
    melds: Vec<(String, Vec<u8>)>,
    flowers: Vec<u8>,
    round_wind: &str,
    seat_wind: &str,
    dealer_streak: Option<i64>,
    supplement: bool,
    last_tile: bool,
    discards: u32,
    own_discards: u32,
    calls: u32,
    from_dealer: bool,
    ready: Option<(bool, u32, u32)>,
) -> PyResult<Vec<(&'static str, i64, i64)>> {
    if values.len() != KEYS.len() {
        return Err(bad("values must match AWARDS"));
    }
    if tile.is_some_and(|t| t >= 34) {
        return Err(bad("tile out of range"));
    }
    let win = match win {
        "tsumo" => Win::Tsumo,
        "ron" => Win::Ron,
        "rob_kong" => Win::RobKong,
        "ba_xian" => Win::BaXian,
        "qi_qiang_yi" => Win::QiQiangYi,
        _ => return Err(bad(format!("unknown win {win:?}"))),
    };
    let mut flower_bits = 0;
    for f in flowers {
        if !(34..42).contains(&f) {
            return Err(bad("flower out of range"));
        }
        flower_bits |= 1 << (f - 34);
    }
    let facts = Facts {
        dealer_streak,
        round_wind: wind(round_wind)?,
        seat_wind: wind(seat_wind)?,
        hand: counts(&hand)?,
        tile,
        melds: &melds.iter().map(meld).collect::<PyResult<Vec<_>>>()?,
        flowers: flower_bits,
        win,
        supplement,
        last_tile,
        discards,
        own_discards,
        calls,
        from_dealer,
        ready: ready.map(|(from_deal, discards, calls)| Ready {
            from_deal,
            discards,
            calls,
        }),
    };
    let items = score::score(&facts, &values).map_err(bad)?;
    Ok(items
        .iter()
        .map(|i| (KEYS[i.award as usize], i.base, i.count))
        .collect())
}

#[pymodule]
fn mahjong16_engine(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("AWARDS", KEYS.to_vec())?;
    // Hand records fingerprint the code by this text, since the installed package has no sources.
    m.add(
        "SOURCE",
        concat!(
            include_str!("lib.rs"),
            include_str!("score.rs"),
            include_str!("shape.rs")
        ),
    )?;
    m.add_function(wrap_pyfunction!(score_hand, m)?)
}
