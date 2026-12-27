//! Rules engine for Taiwanese 16-tile mahjong. It checks a table's settings, plays a hand,
//! scores the win and works out who pays.
//!
//! The `python` feature adds the Python module; without it only the plain Rust rules are built.

pub mod hand;
pub mod payments;
pub mod score;
pub mod shape;

#[cfg(feature = "python")]
mod play;
#[cfg(feature = "python")]
mod python;
#[cfg(feature = "python")]
mod rules;
