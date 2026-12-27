//! The standard opponent of `bots/greedy.py`.

use std::cmp::Reverse;
use std::collections::BTreeMap;
use std::rc::Rc;

use mahjong16_engine::hand::{Action, Phase};
use mahjong16_engine::score::Kind;

use crate::table::Table;

type Counts = [u8; 34];
type Suit = [u8; 9];

#[derive(Clone, Copy, Default)]
struct Shape {
    melds: i16,
    good: i16,
    bad: i16,
    pairs: i16,
    singles: i16,
}

impl Shape {
    fn plus(self, other: Self) -> Self {
        Self {
            melds: self.melds + other.melds,
            good: self.good + other.good,
            bad: self.bad + other.bad,
            pairs: self.pairs + other.pairs,
            singles: self.singles + other.singles,
        }
    }

    fn covers(self, other: Self) -> bool {
        self.melds >= other.melds
            && self.good >= other.good
            && self.bad <= other.bad
            && self.pairs >= other.pairs
            && self.singles <= other.singles
    }

    fn distance(self, fixed: i16) -> i16 {
        let melds = fixed + self.melds;
        let partials = (self.good + self.bad).min((5 - melds).max(0));
        // Either use of a pair counts as a head. Extra pairs add no partials.
        let head = if self.pairs > 0 {
            -1
        } else {
            i16::from(melds < 5)
        };
        (10 - 2 * melds - partials + (melds + partials - 5).max(0) + head).max(-1)
    }

    fn cost(self, fixed: i16) -> i16 {
        103 * self.distance(fixed) + 5 * self.bad + 3 * self.singles.min(13)
    }
}

fn insert(frontier: &mut Vec<Shape>, shape: Shape) {
    if !frontier.iter().any(|s| s.covers(shape)) {
        frontier.retain(|s| !shape.covers(*s));
        frontier.push(shape);
    }
}

// Shared by candidate actions and draws for one decision.
#[derive(Default)]
struct Evaluator {
    suits: BTreeMap<Suit, Rc<[Shape]>>,
}

impl Evaluator {
    fn suit(&mut self, counts: Suit) -> Rc<[Shape]> {
        if let Some(states) = self.suits.get(&counts) {
            return Rc::clone(states);
        }
        let empty = Shape::default();
        let Some(i) = counts.iter().position(|&n| n != 0) else {
            return Rc::from([empty]);
        };
        let mut states = Vec::new();
        let mut take = |indices: &[usize], part: Shape| {
            let mut rest = counts;
            for &index in indices {
                rest[index] -= 1;
            }
            for state in self.suit(rest).iter() {
                insert(&mut states, state.plus(part));
            }
        };
        let meld = Shape { melds: 1, ..empty };
        let bad = Shape { bad: 1, ..empty };
        let good = Shape { good: 1, ..empty };
        let single = Shape {
            singles: 1,
            ..empty
        };
        take(&[i], single);
        if counts[i] >= 2 {
            take(&[i, i], Shape { pairs: 1, ..empty });
        }
        if counts[i] >= 3 {
            take(&[i, i, i], meld);
        }
        if i < 8 && counts[i + 1] > 0 {
            let edge = i == 0 || i == 7;
            take(&[i, i + 1], if edge { bad } else { good });
        }
        if i < 7 && counts[i + 2] > 0 {
            take(&[i, i + 2], bad);
            if counts[i + 1] > 0 {
                take(&[i, i + 1, i + 2], meld);
            }
        }
        let states: Rc<[Shape]> = states.into();
        if self.suits.len() < 4096 {
            self.suits.insert(counts, Rc::clone(&states));
        }
        states
    }

    fn shapes(&mut self, counts: &Counts) -> Vec<Shape> {
        let mut honors = Shape::default();
        for &n in &counts[27..] {
            honors.melds += i16::from(n / 3);
            honors.pairs += i16::from(n % 3 == 2);
            honors.singles += i16::from(n % 3 == 1);
        }
        let mut combined = vec![honors];
        // Adding the same remaining blocks preserves dominance.
        for &block in counts.as_chunks::<9>().0 {
            if block == [0; 9] {
                continue;
            }
            let suit = self.suit(block);
            let mut next = Vec::new();
            for state in combined {
                for &part in suit.iter() {
                    insert(&mut next, state.plus(part));
                }
            }
            combined = next;
        }
        combined
    }

    fn best(&mut self, counts: &Counts, fixed: i16) -> Shape {
        // Equal costs follow the Python Pareto sort order.
        self.shapes(counts)
            .into_iter()
            .min_by_key(|s| (s.cost(fixed), -s.melds, -s.good, s.bad, -s.pairs, s.singles))
            .unwrap()
    }

    fn availability(
        &mut self,
        mut counts: Counts,
        fixed: i16,
        live: &Counts,
        distance: i16,
    ) -> i16 {
        // The maximum shape penalty for 17 tiles is below one distance step (103).
        if distance <= -1 {
            return 0;
        }
        let mut total = 0;
        for (tile, &left) in live.iter().enumerate() {
            if left == 0 || counts[tile] >= 4 {
                continue;
            }
            if counts[tile] == 0 && !near_suited_tile(&counts, tile) {
                continue;
            }
            counts[tile] += 1;
            if self
                .shapes(&counts)
                .iter()
                .any(|s| s.distance(fixed) < distance)
            {
                total += i16::from(left);
            }
            counts[tile] -= 1;
        }
        total
    }
}

fn near_suited_tile(counts: &Counts, tile: usize) -> bool {
    if tile >= 27 {
        return false;
    }
    let start = tile / 9 * 9;
    let low = start.max(tile.saturating_sub(2));
    let high = (start + 8).min(tile + 2);
    counts[low..=high].iter().any(|&n| n > 0)
}

fn live_counts(table: &Table, pid: usize, held: Counts) -> Counts {
    let mut seen = held;
    for (seat, player) in table.hand.players.iter().enumerate() {
        for &(tile, _) in &player.river {
            seen[tile as usize] += 1;
        }
        for meld in &player.melds {
            if seat == pid || meld.kind != Kind::Angang {
                for &tile in &meld.tiles {
                    seen[tile as usize] += 1;
                }
            }
        }
    }
    seen.map(|n| 4u8.saturating_sub(n))
}

/// Return the first legal index with the best greedy ranking.
pub fn choose(table: &Table, pid: usize, legal: &[Action]) -> usize {
    if legal.len() <= 1 {
        return 0;
    }
    if let Some(index) = legal.iter().position(|a| matches!(a, Action::Win)) {
        return index;
    }
    let hand = &table.hand;
    let reaction = hand.phase == Phase::Reaction;
    if !reaction {
        if let Some((_, index)) = legal
            .iter()
            .enumerate()
            .filter_map(|(i, action)| match action {
                Action::Ready { waits, .. } => Some((Reverse(waits.len()), i)),
                _ => None,
            })
            .min()
        {
            return index;
        }
    }

    let me = &hand.players[pid];
    let fixed = me
        .melds
        .iter()
        .filter(|m| matches!(m.kind, Kind::Chi | Kind::Pong | Kind::Gang))
        .count() as i16;
    let mut held = [0; 34];
    for &tile in &me.hand {
        held[tile as usize] += 1;
    }
    let mut all = held;
    if let Some(tile) = me.drawn {
        all[tile as usize] += 1;
    }
    let mut evaluator = Evaluator::default();
    let mut candidates = Vec::new();
    let mut discarded = [false; 34];
    let mut minimum = i16::MAX;
    for (index, action) in legal.iter().enumerate() {
        let mut counts = if reaction { held } else { all };
        let mut fixed = fixed;
        let priority = match *action {
            Action::Discard { tile, .. } if !reaction => {
                let t = tile as usize;
                if discarded[t] {
                    continue;
                }
                discarded[t] = true;
                counts[t] -= 1;
                i16::from(t < 27)
            }
            Action::Pass if reaction => 1,
            Action::Chi([a, b]) if reaction => {
                counts[a as usize] -= 1;
                counts[b as usize] -= 1;
                fixed += 1;
                1
            }
            Action::Pong | Action::Gang if reaction => {
                let gang = matches!(action, Action::Gang);
                counts[hand.last.unwrap().tile as usize] -= if gang { 3 } else { 2 };
                fixed += 1;
                i16::from(!gang)
            }
            _ => continue,
        };
        let shape = evaluator.best(&counts, fixed);
        let distance = shape.distance(fixed);
        if distance < minimum {
            candidates.clear();
            minimum = distance;
        }
        if distance == minimum {
            candidates.push((index, counts, fixed, shape, priority));
        }
    }
    if candidates.len() <= 1 {
        return candidates.first().map_or(0, |c| c.0);
    }
    let live = live_counts(table, pid, all);
    // Pass is the reaction baseline even if it appears later in the legal list.
    candidates
        .into_iter()
        .min_by_key(|&(index, counts, fixed, shape, priority)| {
            let live_draws = evaluator.availability(counts, fixed, &live, minimum);
            (
                -live_draws,
                shape.bad,
                shape.singles,
                priority,
                !matches!(legal[index], Action::Pass),
            )
        })
        .unwrap()
        .0
}
