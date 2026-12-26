//! One hand of play: the wall, draws, claims, kongs and who may win.
//!
//! `Hand` holds every tile and decides every action. Callers pick from `legal` and read what a
//! seat may see; nothing else may change the state.

use crate::score::Kind;
use crate::shape::{is_win, waits, Counts};

pub const SEATS: usize = 4;

/// Tiles 34 and up are flowers.
pub fn is_flower(tile: u8) -> bool {
    tile >= 34
}

#[derive(Clone)]
pub struct Rules {
    pub allow_chi: bool,
    pub allow_pong: bool,
    pub allow_gang: bool,
    pub allow_hu: bool,
    pub allow_ting: bool,
    pub allow_upstream_gang: bool,
    pub allow_kakan_after_pong: bool,
    pub allow_same_tile_after_chi: bool,
    /// Discard the kind at the other end of the chow just claimed.
    pub allow_other_end_after_chi: bool,
    pub allow_same_tile_after_pong: bool,
    /// Letting a pong go blocks it for the same kind until the seat discards.
    pub pass_blocks_pong: bool,
    /// Win with the tile that replaces a kong claimed from another seat.
    pub allow_open_kong_win: bool,
    /// Letting a win go blocks further wins until the seat draws and discards again.
    pub pass_blocks_wins: bool,
    pub flower_wins: bool,
    pub dead_wall_base: usize,
    pub dead_wall_grows: bool,
}

#[derive(Clone, PartialEq, Debug)]
pub enum Action {
    Pass,
    Win,
    Discard {
        tile: u8,
        drawn: bool,
    },
    Ready {
        tile: u8,
        drawn: bool,
        waits: Vec<u8>,
    },
    Chi([u8; 2]),
    Pong,
    Gang,
    Angang(u8),
    Kakan(u8),
}

impl Action {
    /// The same choice, whatever waits the caller wrote down.
    fn matches(&self, other: &Action) -> bool {
        match (self, other) {
            (
                Action::Ready { tile, drawn, .. },
                Action::Ready {
                    tile: t, drawn: d, ..
                },
            ) => (tile, drawn) == (t, d),
            _ => self == other,
        }
    }

    /// Higher claims go first: win, kong, pong, chow.
    fn priority(&self) -> u8 {
        match self {
            Action::Win => 4,
            Action::Gang => 3,
            Action::Pong => 2,
            Action::Chi(_) => 1,
            _ => 0,
        }
    }
}

#[derive(Clone)]
pub struct Meld {
    pub kind: Kind,
    pub tiles: Vec<u8>,
    pub from: Option<usize>,
}

#[derive(Clone, Copy)]
pub struct Declared {
    pub discards: u32,
    /// Melds on the table at the declaration, concealed kongs included.
    pub calls: u32,
    /// Made with the first discard, on a hand that was ready when dealt.
    pub from_deal: bool,
}

#[derive(Clone, Default)]
pub struct Player {
    pub hand: Vec<u8>,
    pub drawn: Option<u8>,
    pub flowers: Vec<u8>,
    pub melds: Vec<Meld>,
    /// Discards nobody claimed, and whether each had just been drawn.
    pub river: Vec<(u8, bool)>,
    pub ready: Option<Declared>,
    /// Dealer only: was the deal ready, noted when a kong before the first discard changes it.
    pub dealt_ready: Option<bool>,
    /// Tile kinds the claim just made keeps from being discarded now.
    pub locked: Vec<u8>,
    /// Tile kinds it could have ponged since its last discard, which it may not pong now.
    pub passed_pongs: Vec<u8>,
    /// Claimed a pong and has not discarded yet.
    pub just_ponged: bool,
    /// May not win until it draws a tile that does not win and discards.
    pub win_blocked: bool,
    /// The last draw counts towards lifting the block.
    pub lifts_block: bool,
}

impl Player {
    fn sets(&self) -> usize {
        5usize.saturating_sub(self.melds.len())
    }

    fn all(&self) -> impl Iterator<Item = u8> + '_ {
        self.hand.iter().copied().chain(self.drawn)
    }

    fn copies(&self, tile: u8) -> usize {
        self.all().filter(|&t| t == tile).count()
    }

    /// Does the tile complete the hand? Settings and blocks are checked elsewhere.
    fn completes(&self, tile: u8) -> bool {
        count(self.hand.iter().copied().chain([tile])).is_some_and(|c| is_win(&c, self.sets()))
    }

    fn waits(&self) -> Vec<u8> {
        open_waits(&self.hand, &self.melds)
    }

    /// Remove copies from the hand first, then the drawn tile.
    fn take(&mut self, tile: u8, copies: usize) {
        for _ in 0..copies {
            if let Some(i) = self.hand.iter().position(|&t| t == tile) {
                self.hand.remove(i);
            } else if self.drawn == Some(tile) {
                self.drawn = None;
            }
        }
    }
}

/// Count tiles, or None when a flower or another unknown tile is among them.
pub fn count(tiles: impl Iterator<Item = u8>) -> Option<Counts> {
    let mut counts = [0; 34];
    for tile in tiles {
        *counts.get_mut(tile as usize)? += 1;
    }
    Some(counts)
}

/// Waits a player could still draw: not the ones whose four copies it already shows or holds.
pub fn open_waits(hand: &[u8], melds: &[Meld]) -> Vec<u8> {
    let sets = 5usize.saturating_sub(melds.len());
    let Some(held) = count(hand.iter().copied()) else {
        return Vec::new();
    };
    let found = waits(&held, sets);
    let mut used = held;
    for tile in melds.iter().flat_map(|m| &m.tiles) {
        if let Some(n) = used.get_mut(*tile as usize) {
            *n += 1;
        }
    }
    (0..34u8)
        .filter(|&t| found & (1 << t) != 0 && used[t as usize] < 4)
        .collect()
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Phase {
    Turn,
    Reaction,
    Done,
}

#[derive(Clone, Copy, PartialEq)]
pub enum FlowerWin {
    /// 八仙過海: one seat holds all eight.
    BaXian,
    /// 七搶一: one seat holds seven and takes the last from its holder.
    QiQiangYi,
}

#[derive(Clone, Copy)]
pub struct Discard {
    pub pid: usize,
    pub tile: u8,
    pub drawn: bool,
}

#[derive(Clone, Copy)]
pub struct Won {
    pub pid: usize,
    /// The seat that pays, or None for a self-drawn win.
    pub payer: Option<usize>,
    pub tile: u8,
    pub flower: Option<FlowerWin>,
    pub robbed_kong: bool,
    /// The tile replaced a kong or a flower.
    pub supplement: bool,
}

/// A claim that took a discard.
pub struct Claim {
    pub pid: usize,
    pub action: Action,
    pub tile: u8,
    pub from: usize,
}

#[derive(Clone)]
pub struct Hand {
    pub rules: Rules,
    /// Normal draws take the last tile and replacements the first.
    pub wall: Vec<u8>,
    /// Seats in playing order.
    pub order: [usize; SEATS],
    pub dealer: usize,
    pub players: [Player; SEATS],
    pub turn: usize,
    pub phase: Phase,
    pub done: bool,
    pub discards: u32,
    pub kongs: usize,
    /// The latest discard until it is claimed or replaced, or the tile of an added kong.
    pub last: Option<Discard>,
    /// `last` is the tile of an added kong that others may rob.
    pub robbing: bool,
    /// Answers in this window; None is still to come.
    pub answers: [Option<Action>; SEATS],
    /// The tile just drawn replaced a kong or a flower.
    pub supplement: bool,
    /// The tile just drawn replaced a claimed kong. True inside when it may win.
    pub open_kong: Option<bool>,
    pub won: Option<Won>,
}

impl Hand {
    /// Deal four rounds of four from the dealer, give it a 17th tile, then replace flowers.
    pub fn deal(rules: Rules, wall: Vec<u8>, order: [usize; SEATS], dealer: usize) -> Hand {
        let mut hand = Hand {
            rules,
            wall,
            order,
            dealer,
            players: Default::default(),
            turn: dealer,
            phase: Phase::Turn,
            done: false,
            discards: 0,
            kongs: 0,
            last: None,
            robbing: false,
            answers: Default::default(),
            supplement: false,
            open_kong: None,
            won: None,
        };
        let seats = hand.seats_from(dealer);
        for _ in 0..4 {
            for pid in seats {
                for _ in 0..4 {
                    let tile = hand.wall.pop();
                    hand.players[pid].hand.extend(tile);
                }
            }
        }
        hand.players[dealer].drawn = hand.wall.pop();
        hand.replace_dealt_flowers(&seats);
        let me = &mut hand.players[dealer];
        me.lifts_block = me.drawn.is_some_and(|tile| !me.completes(tile));
        hand
    }

    /// Each round every seat lays out its flowers and draws as many; new ones wait a round.
    fn replace_dealt_flowers(&mut self, seats: &[usize; SEATS]) {
        while !self.done && self.players.iter().any(|p| p.all().any(is_flower)) {
            for &pid in seats {
                let me = &mut self.players[pid];
                let mut found: Vec<u8> =
                    me.hand.iter().copied().filter(|&t| is_flower(t)).collect();
                me.hand.retain(|&t| !is_flower(t));
                let in_hand = found.len();
                let drawn = me.drawn.take_if(|t| is_flower(*t));
                found.extend(drawn);
                for tile in found {
                    if self.lay_flower(pid, tile) {
                        return;
                    }
                }
                for _ in 0..in_hand {
                    let tile = self.replacement();
                    self.players[pid].hand.extend(tile);
                }
                if drawn.is_some() {
                    self.players[pid].drawn = self.replacement();
                }
            }
        }
    }

    fn index(&self, pid: usize) -> usize {
        self.order.iter().position(|&p| p == pid).unwrap()
    }

    /// Seats after `pid` in playing order: 1 is the next seat.
    pub fn distance(&self, pid: usize, from: usize) -> usize {
        (self.index(pid) + SEATS - self.index(from)) % SEATS
    }

    fn seats_from(&self, pid: usize) -> [usize; SEATS] {
        let start = self.index(pid);
        std::array::from_fn(|i| self.order[(start + i) % SEATS])
    }

    pub fn reserved(&self) -> usize {
        self.rules.dead_wall_base
            + if self.rules.dead_wall_grows {
                self.kongs
            } else {
                0
            }
    }

    fn can_draw(&self) -> bool {
        self.wall.len() > self.reserved()
    }

    /// Would a tile be left after the wall reserves one more for this kong?
    fn can_replace_kong(&self) -> bool {
        self.wall.len() > self.reserved() + self.rules.dead_wall_grows as usize
    }

    fn replacement(&mut self) -> Option<u8> {
        self.can_draw().then(|| self.wall.remove(0))
    }

    /// Lay out a flower. Returns true when it ends the hand.
    fn lay_flower(&mut self, pid: usize, tile: u8) -> bool {
        self.players[pid].flowers.push(tile);
        let held = |p: &Player| p.flowers.len();
        if !self.rules.flower_wins || self.players.iter().map(held).sum::<usize>() < 8 {
            return false;
        }
        let most = (0..SEATS).max_by_key(|&p| held(&self.players[p])).unwrap();
        let (payer, tile, flower) = match held(&self.players[most]) {
            8 => (None, tile, FlowerWin::BaXian),
            7 => {
                let holder = (0..SEATS)
                    .find(|&p| p != most && held(&self.players[p]) == 1)
                    .unwrap();
                let tile = self.players[holder].flowers[0];
                (Some(holder), tile, FlowerWin::QiQiangYi)
            }
            _ => return false,
        };
        self.win(Won {
            pid: most,
            payer,
            tile,
            flower: Some(flower),
            robbed_kong: false,
            supplement: false,
        });
        self.turn = most;
        true
    }

    fn win(&mut self, won: Won) {
        self.won = Some(won);
        self.phase = Phase::Done;
        self.done = true;
        self.robbing = false;
        self.last = None;
        self.answers = Default::default();
    }

    /// Draw for a turn. `kong` is set for a replacement: whether its tile may win if the kong
    /// was claimed, or None for the seat's own kong.
    fn draw(&mut self, pid: usize, kong: Option<Option<bool>>) {
        let unused = self.players[pid].drawn.take();
        self.players[pid].hand.extend(unused);
        self.turn = pid;
        self.phase = Phase::Turn;
        self.supplement = kong.is_some();
        self.open_kong = kong.flatten();
        let mut tile = if !self.can_draw() {
            None
        } else if kong.is_some() {
            Some(self.wall.remove(0))
        } else {
            self.wall.pop()
        };
        while let Some(flower) = tile.filter(|&t| is_flower(t)) {
            self.supplement = true;
            if self.lay_flower(pid, flower) {
                return;
            }
            tile = self.replacement();
        }
        let Some(tile) = tile else {
            self.done = true;
            return;
        };
        let me = &mut self.players[pid];
        me.lifts_block = self.open_kong.is_none() && !me.completes(tile);
        me.drawn = Some(tile);
    }

    fn can_self_draw(&self, pid: usize) -> bool {
        let me = &self.players[pid];
        self.rules.allow_hu
            && self.open_kong.unwrap_or(!me.win_blocked)
            && me.drawn.is_some_and(|tile| me.completes(tile))
    }

    fn discardable(&self, pid: usize) -> impl Iterator<Item = (u8, bool)> + '_ {
        let me = &self.players[pid];
        let ready = me.ready.is_some();
        me.hand
            .iter()
            .filter(move |_| !ready)
            .map(|&t| (t, false))
            .chain(me.drawn.map(|t| (t, true)))
            .filter(|&(t, _)| !me.locked.contains(&t))
    }

    fn hand_after(&self, pid: usize, tile: u8, drawn: bool) -> Vec<u8> {
        let mut me = self.players[pid].clone();
        if !drawn {
            me.take(tile, 1);
            me.hand.extend(me.drawn);
        }
        me.hand
    }

    /// Would some discard leave the dealer ready?
    fn one_discard_from_ready(&self, pid: usize) -> bool {
        self.discardable(pid).any(|(tile, drawn)| {
            !open_waits(&self.hand_after(pid, tile, drawn), &self.players[pid].melds).is_empty()
        })
    }

    fn turn_actions(&self, pid: usize) -> Vec<Action> {
        let me = &self.players[pid];
        let mut actions = Vec::new();
        if self.can_self_draw(pid) {
            actions.push(Action::Win);
        }
        let discards: Vec<_> = self.discardable(pid).collect();
        let (drawn, held): (Vec<_>, Vec<_>) = discards.iter().partition(|d| d.1);
        for &(tile, drawn) in drawn.iter().chain(&held) {
            actions.push(Action::Discard { tile, drawn });
        }
        if me.ready.is_some() {
            return actions;
        }
        if self.rules.allow_ting {
            for (tile, drawn) in discards {
                let waits = open_waits(&self.hand_after(pid, tile, drawn), &me.melds);
                if !waits.is_empty() {
                    actions.push(Action::Ready { tile, drawn, waits });
                }
            }
        }
        if !self.rules.allow_gang || !self.can_replace_kong() {
            return actions;
        }
        if me.drawn.is_some() {
            let mut seen = Vec::new();
            for tile in me.all() {
                if !seen.contains(&tile) {
                    seen.push(tile);
                    if me.copies(tile) == 4 {
                        actions.push(Action::Angang(tile));
                    }
                }
            }
        }
        if me.drawn.is_some() || (me.just_ponged && self.rules.allow_kakan_after_pong) {
            for meld in me.melds.iter().filter(|m| m.kind == Kind::Pong) {
                if me.copies(meld.tiles[0]) > 0 {
                    actions.push(Action::Kakan(meld.tiles[0]));
                }
            }
        }
        actions
    }

    /// What a seat could answer, whether or not it already has.
    pub fn reactions(&self, pid: usize) -> Vec<Action> {
        let Some(last) = self
            .last
            .filter(|l| l.pid != pid && self.phase == Phase::Reaction)
        else {
            return Vec::new();
        };
        let me = &self.players[pid];
        let tile = last.tile;
        let mut actions = vec![Action::Pass];
        // Nobody can go on after the last discard, so it can only be won.
        if !self.robbing && me.ready.is_none() && self.can_draw() {
            let next = self.distance(pid, last.pid) == 1;
            if next && self.rules.allow_chi {
                self.chows(pid, tile, &mut actions);
            }
            if self.rules.allow_pong && me.copies(tile) >= 2 && !me.passed_pongs.contains(&tile) {
                actions.push(Action::Pong);
            }
            if self.rules.allow_gang
                && me.copies(tile) >= 3
                && (!next || self.rules.allow_upstream_gang)
                && self.can_replace_kong()
            {
                actions.push(Action::Gang);
            }
        }
        if self.rules.allow_hu && !me.win_blocked && me.completes(tile) {
            actions.push(Action::Win);
        }
        actions
    }

    fn chows(&self, pid: usize, tile: u8, actions: &mut Vec<Action>) {
        if tile >= 27 {
            return;
        }
        let me = &self.players[pid];
        let suit = |t: u8| t / 9;
        for (a, b) in [(-2i8, -1i8), (-1, 1), (1, 2)] {
            let (a, b) = (tile.wrapping_add_signed(a), tile.wrapping_add_signed(b));
            let same = |t: u8| t < 27 && suit(t) == suit(tile);
            if !same(a) || !same(b) || me.copies(a) == 0 || me.copies(b) == 0 {
                continue;
            }
            // Some kinds are locked, so something else must be left to discard.
            let locked = self.locked_by_chow(tile, a, b);
            let mut left = me.clone();
            left.take(a, 1);
            left.take(b, 1);
            if left.hand.is_empty() || left.hand.iter().any(|t| !locked.contains(t)) {
                actions.push(Action::Chi([a, b]));
            }
        }
    }

    /// Kinds that may not be discarded right after claiming `tile` with `a` and `b`: the same
    /// kind, and the other end when `a` and `b` would have made a chow with it too.
    fn locked_by_chow(&self, tile: u8, a: u8, b: u8) -> Vec<u8> {
        let mut locked = Vec::new();
        if !self.rules.allow_same_tile_after_chi {
            locked.push(tile);
        }
        if !self.rules.allow_other_end_after_chi {
            let other = if tile < a {
                Some(b + 1)
            } else if tile > b {
                a.checked_sub(1)
            } else {
                None
            };
            locked.extend(other.filter(|t| t / 9 == tile / 9));
        }
        locked
    }

    /// Seats that still have to answer, nearest to the discard first.
    pub fn pending(&self) -> Vec<usize> {
        match self.last {
            Some(last) if self.phase == Phase::Reaction => self.seats_from(last.pid)[1..]
                .iter()
                .copied()
                .filter(|&pid| self.answers[pid].is_none())
                .collect(),
            _ => Vec::new(),
        }
    }

    /// What a seat may do now. Empty when it is not asked.
    pub fn legal(&self, pid: usize) -> Vec<Action> {
        if self.done {
            Vec::new()
        } else if self.phase == Phase::Turn && pid == self.turn {
            self.turn_actions(pid)
        } else if self.pending().contains(&pid) {
            self.reactions(pid)
        } else {
            Vec::new()
        }
    }

    /// Would this choice stop the seat from winning for a while?
    pub fn gives_up_win(&self, pid: usize, action: &Action, legal: &[Action]) -> bool {
        self.rules.pass_blocks_wins
            && *action != Action::Win
            && (legal.contains(&Action::Win)
                || (*action == Action::Gang
                    && !self.players[pid].win_blocked
                    && !self.players[pid].waits().is_empty()))
    }

    /// Apply one seat's choice. An illegal one changes nothing.
    pub fn step(&mut self, pid: usize, action: &Action) -> Result<Option<Claim>, &'static str> {
        let legal = self.legal(pid);
        let action = legal
            .iter()
            .find(|a| a.matches(action))
            .cloned()
            .ok_or("this action is not allowed now")?;
        if self.phase == Phase::Reaction {
            return Ok(self.answer(pid, action));
        }
        if self.gives_up_win(pid, &action, &legal) {
            self.players[pid].win_blocked = true;
        }
        match action {
            Action::Win => {
                let tile = self.players[pid].drawn.unwrap();
                self.win(Won {
                    pid,
                    payer: None,
                    tile,
                    flower: None,
                    robbed_kong: false,
                    supplement: self.supplement,
                });
            }
            Action::Discard { tile, drawn } => self.discard(pid, tile, drawn),
            Action::Ready { tile, drawn, .. } => {
                // The drawn tile is held apart, so before the first discard the hand is still
                // the deal. The dealer is dealt a tile more and must discard to become ready.
                let me = &self.players[pid];
                let from_deal = if pid == self.dealer {
                    self.discards == 0 && me.dealt_ready.unwrap_or(true)
                } else {
                    me.river.is_empty() && !me.waits().is_empty()
                };
                self.discard(pid, tile, drawn);
                self.players[pid].ready = Some(Declared {
                    discards: self.discards,
                    calls: self.players.iter().map(|p| p.melds.len() as u32).sum(),
                    from_deal,
                });
            }
            Action::Angang(tile) => {
                let me = &self.players[pid];
                if self.discards == 0 && me.melds.is_empty() {
                    self.players[pid].dealt_ready = Some(self.one_discard_from_ready(pid));
                }
                let me = &mut self.players[pid];
                me.take(tile, 4);
                me.melds.push(Meld {
                    kind: Kind::Angang,
                    tiles: vec![tile; 4],
                    from: None,
                });
                self.kongs += 1;
                self.draw(pid, Some(None));
            }
            Action::Kakan(tile) => {
                self.robbing = true;
                let drawn = self.players[pid].drawn == Some(tile);
                self.open_window(Discard { pid, tile, drawn });
            }
            _ => unreachable!("reactions are answered above"),
        }
        Ok(None)
    }

    fn open_window(&mut self, last: Discard) {
        self.last = Some(last);
        self.phase = Phase::Reaction;
        self.answers = Default::default();
    }

    fn discard(&mut self, pid: usize, tile: u8, drawn: bool) {
        let me = &mut self.players[pid];
        if drawn {
            me.drawn = None;
        } else {
            me.take(tile, 1);
            let kept = me.drawn.take();
            me.hand.extend(kept);
        }
        me.river.push((tile, drawn));
        me.locked.clear();
        me.passed_pongs.clear();
        me.just_ponged = false;
        if self.rules.pass_blocks_wins {
            // Discarding a tile the hand waits for lets that win go too.
            let own_wait = me.waits().contains(&tile);
            me.win_blocked = own_wait || (me.win_blocked && !me.lifts_block);
        }
        me.lifts_block = false;
        self.supplement = false;
        self.open_kong = None;
        self.discards += 1;
        self.open_window(Discard { pid, tile, drawn });
    }

    /// The claim that goes first among the answers so far: highest, then nearest.
    fn best(&self) -> Option<(usize, &Action)> {
        let from = self.last?.pid;
        (0..SEATS)
            .filter_map(|pid| Some((pid, self.answers[pid].as_ref()?)))
            .filter(|(_, a)| **a != Action::Pass)
            .max_by_key(|(pid, a)| (a.priority(), SEATS - self.distance(*pid, from)))
    }

    /// Collect an answer and settle the window once the rest cannot change it.
    fn answer(&mut self, pid: usize, action: Action) -> Option<Claim> {
        self.answers[pid] = Some(action);
        let from = self.last.unwrap().pid;
        let pending = self.pending();
        let rank = |pid: usize, a: &Action| (a.priority(), SEATS - self.distance(pid, from));
        let undecided = match self.best() {
            None => !pending.is_empty(),
            Some((best, a)) => pending.iter().any(|&p| {
                self.reactions(p)
                    .iter()
                    .any(|other| rank(p, other) > rank(best, a))
            }),
        };
        if undecided {
            None
        } else {
            self.settle_window()
        }
    }

    fn settle_window(&mut self) -> Option<Claim> {
        let last = self.last.unwrap();
        let claim = self.best().map(|(pid, a)| (pid, a.clone()));
        // A ready player may still win with the replacement tile, unless it let a win go.
        let kong_may_win = claim.as_ref().is_some_and(|(pid, _)| {
            let lets_win_go =
                self.rules.pass_blocks_wins && self.reactions(*pid).contains(&Action::Win);
            !self.players[*pid].win_blocked && !lets_win_go
        });
        let mut let_go = [false; SEATS];
        for (pid, given_up) in let_go.iter_mut().enumerate() {
            let legal = self.reactions(pid);
            // Only the kong that is really made counts, but a win let go always does.
            *given_up = self.answers[pid].as_ref().is_some_and(|a| {
                let made = claim.as_ref().is_some_and(|c| c.0 == pid);
                self.gives_up_win(pid, a, &legal) && (made || legal.contains(&Action::Win))
            });
        }
        for (pid, given_up) in let_go.into_iter().enumerate() {
            self.players[pid].win_blocked |= given_up;
        }
        if self.rules.pass_blocks_pong {
            for pid in 0..SEATS {
                let answered = self.answers[pid].as_ref();
                if answered.is_some_and(|a| *a != Action::Pong)
                    && self.reactions(pid).contains(&Action::Pong)
                {
                    self.players[pid].passed_pongs.push(last.tile);
                }
            }
        }
        self.answers = Default::default();
        let robbing = std::mem::take(&mut self.robbing);
        let Some((pid, action)) = claim else {
            if robbing {
                self.finish_kakan(last);
            } else {
                self.draw(self.seats_from(last.pid)[1], None);
            }
            return None;
        };
        let tile = last.tile;
        if robbing {
            // A robbed kong is never made; the tile goes to the winner.
            self.players[last.pid].take_kakan(tile);
        } else {
            self.players[last.pid].river.pop();
        }
        self.last = None;
        let locked = match action {
            Action::Chi([a, b]) => self.locked_by_chow(tile, a, b),
            Action::Pong if !self.rules.allow_same_tile_after_pong => vec![tile],
            _ => Vec::new(),
        };
        let me = &mut self.players[pid];
        let mut meld = |kind, tiles| {
            me.melds.push(Meld {
                kind,
                tiles,
                from: Some(last.pid),
            })
        };
        match action {
            Action::Win => self.win(Won {
                pid,
                payer: Some(last.pid),
                tile,
                flower: None,
                robbed_kong: robbing,
                supplement: false,
            }),
            Action::Gang => {
                meld(Kind::Gang, vec![tile; 4]);
                me.take(tile, 3);
                self.kongs += 1;
                let may_win = self.rules.allow_open_kong_win && kong_may_win;
                self.draw(pid, Some(Some(may_win)));
            }
            _ => {
                if let Action::Chi([a, b]) = action {
                    meld(Kind::Chi, vec![a, b, tile]);
                    me.take(a, 1);
                    me.take(b, 1);
                } else {
                    meld(Kind::Pong, vec![tile; 3]);
                    me.take(tile, 2);
                    me.just_ponged = true;
                }
                me.locked = locked;
                me.lifts_block = false;
                self.turn = pid;
                self.phase = Phase::Turn;
            }
        }
        Some(Claim {
            pid,
            action,
            tile,
            from: last.pid,
        })
    }

    fn finish_kakan(&mut self, kong: Discard) {
        let me = &mut self.players[kong.pid];
        me.take_kakan(kong.tile);
        let meld = me
            .melds
            .iter_mut()
            .find(|m| m.kind == Kind::Pong && m.tiles[0] == kong.tile)
            .unwrap();
        meld.kind = Kind::Kakan;
        meld.tiles = vec![kong.tile; 4];
        self.kongs += 1;
        self.last = None;
        self.draw(kong.pid, Some(None));
    }

    /// Copies of each tile a seat has not seen on the table. Its own hand is not taken off.
    pub fn live(&self, viewer: usize) -> [u8; 34] {
        let mut left = [4u8; 34];
        let mut see = |tile: u8| {
            if let Some(n) = left.get_mut(tile as usize) {
                *n = n.saturating_sub(1);
            }
        };
        for (pid, player) in self.players.iter().enumerate() {
            player.river.iter().for_each(|&(tile, _)| see(tile));
            for meld in &player.melds {
                if self.done || pid == viewer || meld.kind != Kind::Angang {
                    meld.tiles.iter().for_each(|&tile| see(tile));
                }
            }
        }
        if let Some(last) = self.last.filter(|_| self.robbing) {
            see(last.tile);
        }
        if let Some(won) = self.won.filter(|w| w.payer.is_some()) {
            see(won.tile);
        }
        left
    }
}

impl Player {
    /// An added kong uses the drawn copy first, else the one in the hand.
    fn take_kakan(&mut self, tile: u8) {
        if self.drawn == Some(tile) {
            self.drawn = None;
        } else {
            self.take(tile, 1);
        }
    }
}
