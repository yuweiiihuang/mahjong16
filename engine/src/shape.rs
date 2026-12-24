//! Hand shapes: five sets and a pair. Tiles 0-26 are suited, 27-33 honours.

pub type Counts = [u8; 34];

/// One way to split the concealed tiles. A set is (is_pung, lowest tile).
pub struct Split {
    pub sets: Vec<(bool, u8)>,
}

fn chow_start(i: usize) -> bool {
    i < 27 && i % 9 < 7
}

/// Can one suit (or the honours) be split into sets plus at most one pair?
fn group_splits(c: &mut [u8], chows: bool, total: u8) -> bool {
    if total == 0 {
        return true;
    }
    if total % 3 == 1 {
        return false;
    }
    let i = c.iter().position(|&n| n > 0).unwrap();
    if c[i] >= 3 {
        c[i] -= 3;
        let ok = group_splits(c, chows, total - 3);
        c[i] += 3;
        if ok {
            return true;
        }
    }
    if chows && i + 2 < c.len() && c[i + 1] > 0 && c[i + 2] > 0 {
        for k in 0..3 {
            c[i + k] -= 1;
        }
        let ok = group_splits(c, chows, total - 3);
        for k in 0..3 {
            c[i + k] += 1;
        }
        if ok {
            return true;
        }
    }
    if total % 3 == 2 && c[i] >= 2 {
        c[i] -= 2;
        let ok = group_splits(c, chows, total - 2);
        c[i] += 2;
        return ok;
    }
    false
}

/// Is this a complete hand, given how many sets are still concealed?
pub fn is_win(counts: &Counts, concealed_sets: usize) -> bool {
    let total: u32 = counts.iter().map(|&n| n as u32).sum();
    if total as usize != concealed_sets * 3 + 2 {
        return false;
    }
    let mut c = *counts;
    let mut pairs = 0;
    for (lo, hi) in [(0, 9), (9, 18), (18, 27), (27, 34)] {
        let group = &mut c[lo..hi];
        let sum: u8 = group.iter().sum();
        if !group_splits(group, lo < 27, sum) {
            return false;
        }
        pairs += (sum % 3 == 2) as u8;
    }
    pairs == 1
}

/// Every tile kind that completes the hand, as a bit set.
pub fn waits(counts: &Counts, concealed_sets: usize) -> u64 {
    let mut found = 0;
    let mut c = *counts;
    for t in 0..34 {
        let near = if t >= 27 {
            c[t] > 0
        } else {
            let base = t - t % 9;
            c[t.saturating_sub(2).max(base)..(t + 3).min(base + 9)]
                .iter()
                .any(|&n| n > 0)
        };
        if near {
            c[t] += 1;
            if is_win(&c, concealed_sets) {
                found |= 1 << t;
            }
            c[t] -= 1;
        }
    }
    found
}

/// Visit every split into `need` sets and one pair, trying pungs first.
pub fn splits(counts: &Counts, need: usize, visit: &mut dyn FnMut(&Split)) {
    fn walk(
        c: &mut Counts,
        from: usize,
        need: usize,
        pair: bool,
        s: &mut Split,
        visit: &mut dyn FnMut(&Split),
    ) {
        let Some(i) = (from..34).find(|&i| c[i] > 0) else {
            if need == 0 && pair {
                visit(s);
            }
            return;
        };
        if need > 0 && c[i] >= 3 {
            c[i] -= 3;
            s.sets.push((true, i as u8));
            walk(c, i, need - 1, pair, s, visit);
            s.sets.pop();
            c[i] += 3;
        }
        if need > 0 && chow_start(i) && c[i + 1] > 0 && c[i + 2] > 0 {
            for k in 0..3 {
                c[i + k] -= 1;
            }
            s.sets.push((false, i as u8));
            walk(c, i, need - 1, pair, s, visit);
            s.sets.pop();
            for k in 0..3 {
                c[i + k] += 1;
            }
        }
        if !pair && c[i] >= 2 {
            c[i] -= 2;
            walk(c, i, need, true, s, visit);
            c[i] += 2;
        }
    }
    let mut c = *counts;
    walk(
        &mut c,
        0,
        need,
        false,
        &mut Split {
            sets: Vec::with_capacity(5),
        },
        visit,
    );
}
