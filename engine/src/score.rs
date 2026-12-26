//! Tai for one winning hand.

use crate::payments::dealer_tai;
use crate::shape::{is_win, splits, waits, Counts};

macro_rules! awards {
    ($($name:ident),* $(,)?) => {
        #[allow(non_camel_case_types)]
        #[derive(Clone, Copy, PartialEq, Debug)]
        pub enum Award { $($name),* }
        pub const KEYS: &[&str] = &[$(stringify!($name)),*];
    };
}

// The tai for each award comes from the table's settings, never from this file.
awards! {
    dealer, quan_feng_ke, men_feng_ke, zheng_hua, hua_gang, zimo, menqing, menqing_zimo, ping_hu,
    dragon_pung, san_an_ke, si_an_ke, wu_an_ke, peng_peng_hu, hun_yi_se, qing_yi_se, zi_yi_se,
    xiao_san_yuan, da_san_yuan, xiao_si_xi, da_si_xi, du_ting, quan_qiu_ren, he_di, hai_di,
    qiang_gang, gang_shang, qi_qiang_yi, ba_xian, di_ting, tian_ting, ren_hu, di_hu, tian_hu,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Kind {
    Chi,
    Pong,
    Gang,
    Angang,
    Kakan,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Win {
    Tsumo,
    Ron,
    RobKong,
    BaXian,
    QiQiangYi,
}

/// A ready declaration. Calls include concealed kongs.
#[derive(Clone, Copy)]
pub struct Ready {
    /// Made with the seat's first discard, on a hand that was ready when dealt.
    pub from_deal: bool,
    pub discards: u32,
    pub calls: u32,
}

pub struct Facts<'a> {
    /// Set only when the winner is the dealer.
    pub dealer_streak: Option<u32>,
    /// 0-3 for east, south, west, north.
    pub round_wind: u8,
    pub seat_wind: u8,
    pub hand: Counts,
    pub tile: Option<u8>,
    pub melds: &'a [(Kind, u8)],
    /// Bit n is flower n + 1.
    pub flowers: u8,
    pub win: Win,
    /// The winning tile replaced a kong or a flower.
    pub supplement: bool,
    pub last_tile: bool,
    pub discards: u32,
    /// The winner's own discards. Only read when nobody has called, so none were claimed.
    pub own_discards: u32,
    pub calls: u32,
    pub from_dealer: bool,
    pub ready: Option<Ready>,
}

pub struct Item {
    pub award: Award,
    pub base: i64,
    pub count: i64,
}

struct Tally<'a> {
    values: &'a [i64],
    items: Vec<Item>,
}

impl Tally<'_> {
    fn add(&mut self, award: Award, count: i64) {
        let base = self.values[award as usize];
        if base != 0 && count != 0 {
            self.items.push(Item { award, base, count });
        }
    }
}

pub fn score(f: &Facts, values: &[i64]) -> Result<Vec<Item>, String> {
    let mut t = Tally {
        values,
        items: Vec::with_capacity(8),
    };
    match f.win {
        Win::BaXian => t.add(Award::ba_xian, 1),
        Win::QiQiangYi => t.add(Award::qi_qiang_yi, 1),
        _ => hand_awards(f, &mut t)?,
    }
    if let Some(streak) = f.dealer_streak {
        // Fixed, because payments add the same amount when the dealer pays.
        t.items.push(Item {
            award: Award::dealer,
            base: dealer_tai(streak),
            count: 1,
        });
    }
    Ok(t.items)
}

fn hand_awards(f: &Facts, t: &mut Tally) -> Result<(), String> {
    let tile = f.tile.ok_or("a winning tile is required")?;
    let concealed = 5usize.checked_sub(f.melds.len()).ok_or("too many melds")?;
    let mut full = f.hand;
    full[tile as usize] += 1;
    if !is_win(&full, concealed) {
        return Err("not a winning hand".into());
    }
    let tsumo = f.win == Win::Tsumo;
    let closed = f.melds.iter().all(|m| m.0 == Kind::Angang);

    // Flowers. Season and plant numbers for one seat are (1,5) (2,6) (3,8) (4,7).
    let own: u8 = [0b0001_0001, 0b0010_0010, 0b1000_0100, 0b0100_1000][f.seat_wind as usize];
    t.add(Award::zheng_hua, (f.flowers & own).count_ones() as i64);
    t.add(
        Award::hua_gang,
        (f.flowers & 0x0f == 0x0f) as i64 + (f.flowers & 0xf0 == 0xf0) as i64,
    );

    match (closed, tsumo) {
        (true, true) => t.add(Award::menqing_zimo, 1),
        (true, false) => t.add(Award::menqing, 1),
        (false, true) => t.add(Award::zimo, 1),
        _ => {}
    }
    if f.last_tile {
        t.add(if tsumo { Award::hai_di } else { Award::he_di }, 1);
    }
    // Flowers replaced during the deal are not draws, so 天胡 never adds this.
    let opening = f.discards == 0 && f.calls == 0;
    if tsumo && f.supplement && !opening {
        t.add(Award::gang_shang, 1);
    }
    if f.win == Win::RobKong {
        t.add(Award::qiang_gang, 1);
    }
    // All five sets claimed from others already includes the single wait.
    if !tsumo && f.melds.len() == 5 && f.melds.iter().all(|m| m.0 != Kind::Angang) {
        t.add(Award::quan_qiu_ren, 1);
    } else if waits(&f.hand, concealed).count_ones() == 1 {
        t.add(Award::du_ting, 1);
    }

    // Suits and honours count the same in every split.
    let mut sets = full;
    let mut suits = 0u8;
    for &(kind, first) in f.melds {
        for k in 0..3 {
            sets[first as usize + if kind == Kind::Chi { k } else { 0 }] += 1;
        }
    }
    for (i, _) in sets.iter().enumerate().filter(|(_, &n)| n > 0) {
        suits |= 1 << (i / 9);
    }
    let honours = suits & 8 != 0;
    match (suits & 7).count_ones() {
        0 => t.add(Award::zi_yi_se, 1),
        1 => t.add(
            if honours {
                Award::hun_yi_se
            } else {
                Award::qing_yi_se
            },
            1,
        ),
        _ => {}
    }
    let pungs = |r: std::ops::Range<usize>| sets[r].iter().filter(|&&n| n >= 3).count() as i64;
    let pair = |r: std::ops::Range<usize>| sets[r].contains(&2);
    match (pungs(31..34), pair(31..34)) {
        (3, _) => t.add(Award::da_san_yuan, 1),
        (2, true) => t.add(Award::xiao_san_yuan, 1),
        (n, _) => t.add(Award::dragon_pung, n),
    }
    let winds = pungs(27..31);
    if winds == 4 {
        t.add(Award::da_si_xi, 1);
    } else {
        if winds == 3 && pair(27..31) {
            t.add(Award::xiao_si_xi, 1);
        }
        t.add(
            Award::quan_feng_ke,
            (sets[27 + f.round_wind as usize] >= 3) as i64,
        );
        t.add(
            Award::men_feng_ke,
            (sets[27 + f.seat_wind as usize] >= 3) as i64,
        );
    }

    // Everything below must come from one split, so keep the split worth most.
    let v = t.values;
    let open_pungs = f.melds.iter().filter(|m| m.0 != Kind::Chi).count();
    let hidden_kongs = f.melds.iter().filter(|m| m.0 == Kind::Angang).count();
    let plain = !tsumo && f.flowers == 0 && !honours && open_pungs == 0;
    let mut best: (i64, Option<Award>, bool, bool) = (-1, None, false, false);
    splits(&full, concealed, &mut |s| {
        let hidden = s.sets.iter().filter(|x| x.0).count();
        let all_pungs = hidden + open_pungs == 5;
        // The winning tile may sit in any set that contains it, or in the pair.
        let mut in_pung = false;
        let mut elsewhere = false;
        let mut two_sided = false;
        let mut left = full[tile as usize];
        for &(pung, first) in &s.sets {
            if pung && first == tile {
                in_pung = true;
                left -= 3;
            } else if !pung && (first..first + 3).contains(&tile) {
                elsewhere = true;
                left -= 1;
                let rank = first % 9;
                two_sided |= (tile == first && rank < 6) || (tile == first + 2 && rank > 0);
            }
        }
        elsewhere |= left > 0;
        let completed_by_claim = !tsumo && in_pung && !elsewhere;
        let ke = match hidden + hidden_kongs - completed_by_claim as usize {
            5 => Some(Award::wu_an_ke),
            4 => Some(Award::si_an_ke),
            3 => Some(Award::san_an_ke),
            _ => None,
        };
        let ping = plain && hidden == 0 && two_sided;
        let total = ke.map_or(0, |a| v[a as usize])
            + if all_pungs {
                v[Award::peng_peng_hu as usize]
            } else {
                0
            }
            + if ping { v[Award::ping_hu as usize] } else { 0 };
        if total > best.0 {
            best = (total, ke, all_pungs, ping);
        }
    });
    if let Some(ke) = best.1 {
        t.add(ke, 1);
    }
    t.add(Award::peng_peng_hu, best.2 as i64);
    t.add(Award::ping_hu, best.3 as i64);

    if let Some(r) = f.ready {
        // Before the dealer's first discard only its own concealed kongs can be on the table.
        if r.from_deal && (r.calls == 0 || f.dealer_streak.is_some()) {
            t.add(Award::tian_ting, 1);
        } else if r.calls == 0 && r.discards <= 8 {
            t.add(Award::di_ting, 1);
        }
    }
    if f.calls == 0 {
        // Without calls every draw is followed by a discard, so none means the first turn.
        let first_turn = f.own_discards == 0;
        if tsumo && f.discards == 0 {
            t.add(Award::tian_hu, 1);
        } else if (tsumo && first_turn) || (f.win == Win::Ron && f.discards == 1) {
            t.add(Award::di_hu, 1);
        } else if f.win == Win::Ron && first_turn && !f.from_dealer {
            t.add(Award::ren_hu, 1);
        }
    }
    Ok(())
}
