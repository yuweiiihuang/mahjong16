//! Rules engine for Taiwanese 16-tile mahjong. It checks a table's settings, plays a hand,
//! scores the win and works out who pays.

mod hand;
mod payments;
mod play;
mod rules;
mod score;
mod shape;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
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
    let kind = play::meld_kind(kind)?;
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
    dealer_streak: Option<u32>,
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

/// Settle a table's rules, returning a value for every setting.
///
/// A setting comes from `given`, else from `profile`, else from its default; None counts as left
/// out. Raises ValueError for an unknown setting, an unusable value or settings that conflict.
#[pyfunction]
fn resolve_rules<'py>(
    given: &Bound<'py, PyDict>,
    profile: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyDict>> {
    rules::resolve(given, profile)
}

/// Check tai by award name; `label` names the source in errors. Raises ValueError for an unknown award or an unusable number.
#[pyfunction]
fn check_tai<'py>(label: &str, table: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyDict>> {
    rules::tai(label, table)
}

/// List the tai for each name in `AWARDS`; `changes` replace the table's and missing awards are 0.
#[pyfunction]
fn award_values(
    table: &Bound<PyDict>,
    changes: &Bound<PyDict>,
    winds_and_flowers: bool,
) -> PyResult<Vec<i64>> {
    rules::values(table, changes, winds_and_flowers)
}

/// Return the net points for each seat after a win.
///
/// `payer` is None when the winner drew the tile and every other seat pays. `tai` is the
/// winner's total, a winning dealer's own bonus included. `tai_cap` limits each share.
#[pyfunction]
#[pyo3(signature = (*, winner, payer, dealer, dealer_streak, tai, base_points, tai_points, tai_cap))]
#[allow(clippy::too_many_arguments)]
fn settle_win(
    winner: usize,
    payer: Option<usize>,
    dealer: usize,
    dealer_streak: u32,
    tai: i64,
    base_points: i64,
    tai_points: i64,
    tai_cap: Option<i64>,
) -> PyResult<Vec<i64>> {
    if winner > 3 || dealer > 3 || payer.is_some_and(|p| p > 3 || p == winner) {
        return Err(bad("seat out of range"));
    }
    if tai < 0 || base_points < 0 || tai_points < 0 || tai_cap.is_some_and(|c| c < 0) {
        return Err(bad("tai and points cannot be negative"));
    }
    let win = payments::Win {
        winner,
        payer,
        dealer,
        streak: dealer_streak,
        tai,
    };
    let stakes = payments::Stakes {
        base: base_points,
        per_tai: tai_points,
        cap: tai_cap,
    };
    payments::payments(&win, &stakes)
        .map(|net| net.to_vec())
        .ok_or_else(|| bad("amount too large"))
}

#[pymodule]
fn mahjong16_engine(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("AWARDS", KEYS.to_vec())?;
    // Hand records fingerprint the code by this text, since the installed package has no sources.
    m.add(
        "SOURCE",
        concat!(
            include_str!("hand.rs"),
            include_str!("lib.rs"),
            include_str!("payments.rs"),
            include_str!("play.rs"),
            include_str!("rules.rs"),
            include_str!("score.rs"),
            include_str!("shape.rs")
        ),
    )?;
    m.add("PROFILE_SETTINGS", rules::profile_settings())?;
    m.add_class::<play::PyHand>()?;
    m.add_function(wrap_pyfunction!(play::is_win, m)?)?;
    m.add_function(wrap_pyfunction!(play::waits, m)?)?;
    m.add_function(wrap_pyfunction!(resolve_rules, m)?)?;
    m.add_function(wrap_pyfunction!(check_tai, m)?)?;
    m.add_function(wrap_pyfunction!(award_values, m)?)?;
    m.add_function(wrap_pyfunction!(settle_win, m)?)?;
    m.add_function(wrap_pyfunction!(score_hand, m)?)
}
