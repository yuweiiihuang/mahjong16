//! Points that change hands when a hand is won.

/// One finished hand, as far as the payments need it.
pub struct Win {
    pub winner: usize,
    /// The seat that discarded the winning tile or lost it to a robbed kong. None means the
    /// winner drew it and every other seat pays.
    pub payer: Option<usize>,
    pub dealer: usize,
    pub streak: u32,
    /// The winner's tai. A winning dealer's 2N+1 is already in it.
    pub tai: i64,
}

pub struct Stakes {
    pub base: i64,
    pub per_tai: i64,
    /// The most tai one share may count, the dealer's 2N+1 included.
    pub cap: Option<i64>,
}

/// Extra tai on every share the dealer receives or pays, after winning `streak` hands in a row.
pub fn dealer_tai(streak: u32) -> i64 {
    2 * streak as i64 + 1
}

/// Net change for each seat. None when the amounts are too large to count.
pub fn payments(win: &Win, stakes: &Stakes) -> Option<[i64; 4]> {
    let mut net = [0i64; 4];
    for seat in 0..4 {
        if seat == win.winner || win.payer.is_some_and(|payer| payer != seat) {
            continue;
        }
        let mut tai = win.tai;
        if seat == win.dealer {
            tai = tai.checked_add(dealer_tai(win.streak))?;
        }
        if let Some(cap) = stakes.cap {
            tai = tai.min(cap);
        }
        let share = tai.checked_mul(stakes.per_tai)?.checked_add(stakes.base)?;
        net[seat] = -share;
        net[win.winner] = net[win.winner].checked_add(share)?;
    }
    Some(net)
}
