//! The settings a table can change, their defaults, and which values are refused.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyString};

use crate::score::{Award, KEYS};

#[derive(Clone, Copy)]
enum Kind {
    /// On or off, with the default.
    Flag(bool),
    /// A whole number: default, lowest and highest.
    Whole(i64, i64, i64),
    /// As `Whole`, but may be left out for no limit.
    Limit(i64, i64),
    /// How many tiles the dead wall keeps.
    DeadWall,
    /// Tai that replace the scoring table's, by award.
    Tai,
}

struct Setting {
    name: &'static str,
    kind: Kind,
    /// Rule profile files may set it.
    profile: bool,
}

const fn code(name: &'static str, kind: Kind) -> Setting {
    Setting {
        name,
        kind,
        profile: false,
    }
}

const fn table(name: &'static str, kind: Kind) -> Setting {
    Setting {
        name,
        kind,
        profile: true,
    }
}

use Kind::*;

const MAX_POINTS: i64 = 1_000_000;
const MAX_TAI: i64 = 10_000;
/// What is left after four hands of 16, the dealer's first draw and replacing every flower.
const MAX_DEAD_WALL: i64 = 71;

const SETTINGS: &[Setting] = &[
    code("n_players", Whole(4, 4, 4)),
    code("initial_hand", Whole(16, 16, 16)),
    code("allow_chi", Flag(true)),
    code("allow_pong", Flag(true)),
    code("allow_gang", Flag(true)),
    code("allow_hu", Flag(true)),
    code("allow_ting", Flag(true)),
    table("allow_upstream_gang", Flag(false)),
    table("allow_immediate_kakan_after_pong", Flag(false)),
    table("allow_same_tile_discard_after_chi", Flag(false)),
    table("allow_other_end_discard_after_chi", Flag(false)),
    table("allow_same_tile_discard_after_pong", Flag(false)),
    table("pass_blocks_pong", Flag(true)),
    table("allow_open_kong_draw_win", Flag(false)),
    table("pass_blocks_wins", Flag(true)),
    table("include_flowers", Flag(true)),
    table("dead_wall_mode", DeadWall),
    table("dead_wall_base", Whole(16, 0, MAX_DEAD_WALL)),
    table("randomize_seating_and_dealer", Flag(true)),
    table("enable_wind_flower_scoring", Flag(true)),
    table("enable_flower_wins", Flag(true)),
    table("base_points", Whole(100, 0, MAX_POINTS)),
    table("tai_points", Whole(20, 0, MAX_POINTS)),
    table("tai_cap", Limit(1, MAX_TAI)),
    table("award_tai", Tai),
];

/// Names that a rule profile file may set.
pub fn profile_settings() -> Vec<&'static str> {
    SETTINGS
        .iter()
        .filter(|s| s.profile)
        .map(|s| s.name)
        .collect()
}

/// `label` says what holds the value: a rule setting or a scoring table file.
fn refuse(label: &str, expected: &str, value: &Bound<PyAny>) -> PyErr {
    match value.repr() {
        Ok(shown) => PyValueError::new_err(format!("{label} must be {expected}, not {shown}.")),
        Err(error) => error,
    }
}

fn flag(label: &str, value: &Bound<PyAny>) -> PyResult<bool> {
    let number = value.is_instance_of::<PyInt>() || value.is_instance_of::<PyFloat>();
    if let Ok(on) = value.cast::<PyBool>() {
        return Ok(on.is_true());
    } else if number && value.eq(0)? {
        return Ok(false);
    } else if number && value.eq(1)? {
        return Ok(true);
    } else if let Ok(text) = value.cast::<PyString>() {
        match text.to_string().trim().to_lowercase().as_str() {
            "true" | "1" | "yes" | "on" => return Ok(true),
            "false" | "0" | "no" | "off" => return Ok(false),
            _ => {}
        }
    }
    Err(refuse(label, "true or false", value))
}

fn whole(label: &str, value: &Bound<PyAny>, low: i64, high: i64) -> PyResult<i64> {
    let number = if value.is_instance_of::<PyBool>() {
        None
    } else if value.is_instance_of::<PyInt>() {
        value.extract::<i64>().ok()
    } else if let Ok(text) = value.cast::<PyString>() {
        let text = text.to_string();
        let digits = text.trim();
        let plain = digits.bytes().all(|b| b.is_ascii_digit());
        digits.parse().ok().filter(|_| plain)
    } else {
        None
    };
    number.filter(|n| (low..=high).contains(n)).ok_or_else(|| {
        let expected = if low == high {
            low.to_string()
        } else {
            format!("a whole number from {low} to {high}")
        };
        refuse(label, &expected, value)
    })
}

/// Read tai by award name. The dealer's 2N+1 cannot be changed, so only its usual 1 is accepted.
pub fn tai<'py>(label: &str, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyDict>> {
    let given = value
        .cast::<PyDict>()
        .map_err(|_| refuse(label, "a list of tai by award", value))?;
    let mut unknown = Vec::new();
    for key in given.keys() {
        let key = key.str()?.to_string();
        if !KEYS.contains(&key.as_str()) {
            unknown.push(key);
        }
    }
    if !unknown.is_empty() {
        unknown.sort();
        return Err(PyValueError::new_err(format!(
            "{label} has unknown awards: {}",
            unknown.join(", ")
        )));
    }
    let clean = PyDict::new(value.py());
    for (key, value) in given {
        let award = key.str()?.to_string();
        let shown = format!("{label}: {award}");
        if award == KEYS[Award::dealer as usize] {
            clean.set_item(key, whole(&shown, &value, 1, 1)?)?;
        } else {
            clean.set_item(key, whole(&shown, &value, 0, MAX_TAI)?)?;
        }
    }
    Ok(clean)
}

fn read<'py>(
    setting: &Setting,
    value: Option<Bound<'py, PyAny>>,
    py: Python<'py>,
) -> PyResult<Bound<'py, PyAny>> {
    let label = &format!("Rule setting {}", setting.name);
    Ok(match (setting.kind, value) {
        (Flag(default), None) => PyBool::new(py, default).to_owned().into_any(),
        (Flag(_), Some(v)) => PyBool::new(py, flag(label, &v)?).to_owned().into_any(),
        (Whole(default, ..), None) => default.into_pyobject(py)?.into_any(),
        (Whole(_, low, high), Some(v)) | (Limit(low, high), Some(v)) => {
            whole(label, &v, low, high)?.into_pyobject(py)?.into_any()
        }
        (Limit(..), None) => py.None().into_bound(py),
        (DeadWall, None) => PyString::new(py, "fixed").into_any(),
        (DeadWall, Some(v)) => {
            let mode = match v.cast::<PyString>() {
                Ok(text) => text.to_string().trim().to_lowercase(),
                Err(_) => String::new(),
            };
            if !["fixed", "gang_plus_one"].contains(&mode.as_str()) {
                return Err(refuse(label, "'fixed' or 'gang_plus_one'", &v));
            }
            PyString::new(py, &mode).into_any()
        }
        (Tai, None) => PyDict::new(py).into_any(),
        (Tai, Some(v)) => tai(label, &v)?.into_any(),
    })
}

fn present<'py>(from: &Bound<'py, PyDict>, name: &str) -> PyResult<Option<Bound<'py, PyAny>>> {
    Ok(from.get_item(name)?.filter(|v| !v.is_none()))
}

/// Settle every setting: the caller's value, else the profile's, else the default.
pub fn resolve<'py>(
    given: &Bound<'py, PyDict>,
    profile: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = given.py();
    for (from, profile) in [(given, false), (profile, true)] {
        for key in from.keys() {
            let key = key.str()?.to_string();
            if !SETTINGS
                .iter()
                .any(|s| s.name == key && (s.profile || !profile))
            {
                return Err(PyValueError::new_err(format!(
                    "Unknown rule setting: {key}"
                )));
            }
        }
    }
    let rules = PyDict::new(py);
    for setting in SETTINGS {
        let value = match present(given, setting.name)? {
            Some(value) => Some(value),
            None => present(profile, setting.name)?,
        };
        rules.set_item(setting.name, read(setting, value, py)?)?;
    }

    let on = |name: &str| -> PyResult<bool> { rules.get_item(name)?.unwrap().extract() };
    if !on("include_flowers")? && on("enable_flower_wins")? {
        let asked = present(given, "enable_flower_wins")?.is_some()
            || (present(profile, "enable_flower_wins")?.is_some()
                && present(given, "include_flowers")?.is_none());
        if asked {
            return Err(PyValueError::new_err(
                "Rule setting enable_flower_wins needs include_flowers: \
                 there are no flowers to collect.",
            ));
        }
        rules.set_item("enable_flower_wins", false)?;
    }
    Ok(rules)
}

/// Tai for each award in `KEYS` order: the table's, with this table's own changes on top.
pub fn values(
    table: &Bound<PyDict>,
    changes: &Bound<PyDict>,
    winds_and_flowers: bool,
) -> PyResult<Vec<i64>> {
    use Award::*;
    let off = [zheng_hua, hua_gang, quan_feng_ke, men_feng_ke];
    KEYS.iter()
        .enumerate()
        .map(|(i, key)| {
            if !winds_and_flowers && off.iter().any(|&a| a as usize == i) {
                return Ok(0);
            }
            match present(changes, key)?.or(present(table, key)?) {
                Some(value) => value.extract(),
                None => Ok(0),
            }
        })
        .collect()
}
