//! A whole table for one player: hand after hand, with the opponents' moves in between.
//!
//! Nothing here is random. The host deals: it brings the seat draw, the dice and the shuffled
//! wall. The numbers a hand began with and the moves made since are enough to rebuild it.

use mahjong16_engine::hand::{Action, Claim, Hand, Phase, SEATS};
use mahjong16_engine::score::Item;

use crate::greedy;
use crate::json::Json;
use crate::neural::Model;
use crate::table::{code, Settings, Table};

/// The player's seat. The others are opponents.
pub const HUMAN: usize = 0;
const WINDS: u8 = 4;
/// How many numbers `Start::write` gives before the wall.
const HEAD: usize = 6 + 3 * SEATS + 3;

/// Everything a hand began with.
#[derive(Clone)]
pub struct Start {
    /// Counts from 1.
    pub round: u32,
    /// Seats in playing order; the first is east until seats are drawn again.
    pub order: [usize; SEATS],
    pub dealer: usize,
    pub streak: u32,
    /// Dealers who have passed the deal on in this round wind.
    pub passed: u32,
    pub round_wind: u8,
    /// Finished 將, each four round winds long.
    pub jang: u32,
    pub totals: [i64; SEATS],
    /// Which opponents play the advanced level.
    pub advanced: [bool; SEATS],
    pub dice: [u8; 3],
    pub wall: Vec<u8>,
}

/// What the host draws for a hand. `seats` is used only when seats are drawn.
pub struct Draw {
    pub seats: [usize; SEATS],
    pub dice: [u8; 3],
    pub wall: Vec<u8>,
}

fn seats_from(bytes: &[i32]) -> Option<[usize; SEATS]> {
    let seats: [usize; SEATS] = std::array::from_fn(|i| bytes[i] as usize);
    (0..SEATS).all(|pid| seats.contains(&pid)).then_some(seats)
}

fn deal_from(numbers: &[i32], settings: &Settings) -> Option<([u8; 3], Vec<u8>)> {
    let (dice, wall) = numbers.split_at(3);
    let rolled = dice.iter().all(|d| (1..=6).contains(d));
    let dice = std::array::from_fn(|i| dice[i] as u8);
    let mut seen = [0; 42];
    for &tile in wall {
        *seen.get_mut(usize::try_from(tile).ok()?)? += 1;
    }
    let flowers = settings.flowers as usize;
    let complete = (0..34).all(|t| seen[t] == 4) && (34..42).all(|t| seen[t] == flowers);
    (complete && rolled).then(|| (dice, wall.iter().map(|&t| t as u8).collect()))
}

impl Draw {
    /// Four seats, three dice, then the wall. None unless every tile is there once.
    pub fn read(numbers: &[i32], settings: &Settings) -> Option<Draw> {
        (numbers.len() == SEATS + 3 + settings.wall()).then_some(())?;
        let (dice, wall) = deal_from(&numbers[SEATS..], settings)?;
        Some(Draw {
            seats: seats_from(numbers)?,
            dice,
            wall,
        })
    }
}

impl Start {
    pub fn write(&self) -> Vec<i32> {
        let mut out = vec![
            self.round as i32,
            self.dealer as i32,
            self.streak as i32,
            self.passed as i32,
            self.round_wind as i32,
            self.jang as i32,
        ];
        out.extend(self.order.map(|p| p as i32));
        out.extend(self.totals.map(|t| t as i32));
        out.extend(self.advanced.map(|a| a as i32));
        out.extend(self.dice.iter().chain(&self.wall).map(|&n| n as i32));
        out
    }

    /// How many numbers `write` gives.
    pub fn length(settings: &Settings) -> usize {
        HEAD + settings.wall()
    }

    pub fn read(numbers: &[i32], settings: &Settings) -> Option<Start> {
        (numbers.len() == Start::length(settings)).then_some(())?;
        let count = |i: usize| u32::try_from(numbers[i]).ok();
        let rest = &numbers[6..];
        let (dice, wall) = deal_from(&rest[3 * SEATS..], settings)?;
        let start = Start {
            round: count(0)?,
            dealer: count(1)? as usize,
            streak: count(2)?,
            passed: count(3)?,
            round_wind: u8::try_from(numbers[4]).ok()?,
            jang: count(5)?,
            order: seats_from(rest)?,
            totals: std::array::from_fn(|i| rest[SEATS + i] as i64),
            advanced: std::array::from_fn(|i| rest[2 * SEATS + i] != 0),
            dice,
            wall,
        };
        let valid = start.round > 0
            && start.dealer < SEATS
            && (start.passed as usize) < SEATS
            && start.round_wind < WINDS;
        valid.then_some(start)
    }

    /// The dice total, counted along the seats with the dealer as one, opens the wall.
    pub fn opener(&self) -> usize {
        let dealer = self.order.iter().position(|&p| p == self.dealer).unwrap();
        let total: usize = self.dice.iter().map(|&d| d as usize).sum();
        self.order[(dealer + total - 1) % SEATS]
    }
}

pub struct Settlement {
    pub items: Vec<Item>,
    pub payments: [i64; SEATS],
}

/// An accepted choice.
pub struct Step {
    pub pid: usize,
    pub action: Action,
    /// Made on the seat's own turn, not in answer to a discard.
    pub turn: bool,
}

/// Something every seat saw happen.
pub enum Event {
    Move(usize, Action),
    Claim(Claim),
}

pub struct Session {
    /// Fixed once the first hand is dealt.
    pub settings: Settings,
    /// None until the first hand is dealt.
    pub start: Option<Start>,
    pub table: Table,
    /// Every accepted choice of this hand, also passes and claims that lost.
    pub steps: Vec<Step>,
    pub events: Vec<Event>,
    /// Moves of this hand that changed what the player may do. A choice made for an older count is stale.
    pub moves: u32,
    pub settlement: Option<Settlement>,
    pub totals: [i64; SEATS],
    /// Opponents for the hand in play, and for the next one.
    pub advanced: [bool; SEATS],
    pub next_advanced: [bool; SEATS],
    /// Advanced seats that play the standard level for this hand because the model was missing.
    pub degraded: [bool; SEATS],
    pub auto_discard: bool,
}

/// Frames for the page to play back, or None when nobody watches.
type Frames<'a> = Option<&'a mut Vec<Json>>;

impl Default for Session {
    fn default() -> Session {
        let settings = Settings::default();
        Session {
            start: None,
            table: Table {
                hand: Hand::deal(settings.rules.clone(), Vec::new(), [0, 1, 2, 3], 0),
                opener: 0,
                round_wind: 0,
                streak: 0,
            },
            settings,
            steps: Vec::new(),
            events: Vec::new(),
            moves: 0,
            settlement: None,
            totals: [1000; SEATS],
            advanced: [false; SEATS],
            next_advanced: [false; SEATS],
            degraded: [false; SEATS],
            auto_discard: true,
        }
    }
}

impl Session {
    pub fn waiting(&self) -> bool {
        self.start.is_none()
    }

    /// Dealer, streak and winds for the next hand, given how this one ended.
    fn following(&self, draw: Draw) -> Start {
        let Some(last) = &self.start else {
            return Start {
                round: 1,
                order: draw.seats,
                dealer: draw.seats[0],
                streak: 0,
                passed: 0,
                round_wind: 0,
                jang: 0,
                totals: self.totals,
                advanced: self.next_advanced,
                dice: draw.dice,
                wall: draw.wall,
            };
        };
        let mut next = Start {
            round: last.round + 1,
            totals: self.totals,
            advanced: self.next_advanced,
            dice: draw.dice,
            wall: draw.wall,
            ..last.clone()
        };
        let winner = self.table.hand.won.map(|w| w.pid);
        if winner.is_none_or(|pid| pid == last.dealer) {
            next.streak += 1;
            return next;
        }
        let at = last.order.iter().position(|&p| p == last.dealer).unwrap();
        next.dealer = last.order[(at + 1) % SEATS];
        next.streak = 0;
        next.passed += 1;
        if next.passed as usize == SEATS {
            next.passed = 0;
            next.round_wind = (last.round_wind + 1) % WINDS;
            if next.round_wind == 0 {
                next.jang += 1;
                next.order = draw.seats;
                next.dealer = draw.seats[0];
            }
        }
        next
    }

    fn deal(&mut self, start: Start) {
        self.table = Table {
            hand: Hand::deal(
                self.settings.rules.clone(),
                start.wall.clone(),
                start.order,
                start.dealer,
            ),
            opener: start.opener(),
            round_wind: start.round_wind,
            streak: start.streak,
        };
        self.totals = start.totals;
        self.advanced = start.advanced;
        self.next_advanced = start.advanced;
        self.degraded = [false; SEATS];
        self.settlement = None;
        self.moves = 0;
        self.steps.clear();
        self.events.clear();
        self.start = Some(start);
    }

    /// Deal the first or next hand and play up to the player's first choice.
    pub fn next(&mut self, draw: Draw, model: Option<&Model>, frames: Frames) -> bool {
        if !self.waiting() && !self.table.hand.done {
            return false;
        }
        self.deal(self.following(draw));
        self.advance(model, frames);
        true
    }

    /// Rebuild a hand from what it began with and its moves, without choosing any of them again.
    pub fn restore(
        settings: Settings,
        start: Start,
        steps: &[(usize, u32)],
        model: Option<&Model>,
        auto_discard: bool,
    ) -> Option<Session> {
        let mut session = Session {
            settings,
            auto_discard,
            ..Session::default()
        };
        session.deal(start);
        for &(pid, wanted) in steps {
            let legal = session.table.hand.legal((pid < SEATS).then_some(pid)?);
            let action = legal.into_iter().find(|a| code(a) == wanted)?;
            session.apply(pid, action, None);
        }
        session.advance(model, None);
        Some(session)
    }

    /// Take the player's choice, then play on to the next one. False when it is not allowed now.
    pub fn act(&mut self, wanted: u32, model: Option<&Model>, frames: Frames) -> bool {
        if self.waiting() {
            return false;
        }
        let legal = self.table.hand.legal(HUMAN);
        let Some(action) = legal.into_iter().find(|a| code(a) == wanted) else {
            return false;
        };
        let mut frames = frames;
        self.apply(HUMAN, action, frames.as_deref_mut());
        self.advance(model, frames);
        true
    }

    /// Choose the opponents' levels. A hand in play keeps the ones it began with.
    pub fn set_advanced(&mut self, advanced: [bool; SEATS]) {
        self.next_advanced = advanced;
        if self.waiting() {
            self.advanced = advanced;
        }
    }

    /// Choose whether a ready player's drawn tile is thrown without asking, also right now.
    pub fn set_auto_discard(&mut self, on: bool, model: Option<&Model>, frames: Frames) {
        self.auto_discard = on;
        if !self.waiting() && !self.table.hand.done {
            self.advance(model, frames);
        }
    }

    fn apply(&mut self, pid: usize, action: Action, frames: Frames) {
        let before = self.table.hand.phase;
        let claim = self.table.hand.step(pid, &action).unwrap();
        self.steps.push(Step {
            pid,
            action: action.clone(),
            turn: before == Phase::Turn,
        });
        if before != Phase::Reaction || self.table.hand.phase != Phase::Reaction {
            self.moves += 1;
        }
        // A claim that is still open or lost may name tiles hidden in a hand, so it is no event.
        let (pid, action) = match claim {
            Some(claim) => {
                let shown = (claim.pid, claim.action.clone());
                self.events.push(Event::Claim(claim));
                shown
            }
            None if before == Phase::Turn => {
                self.events.push(Event::Move(pid, action.clone()));
                (pid, action)
            }
            None => return,
        };
        if self.events.len() > 60 {
            self.events.remove(0);
        }
        self.frame(frames, pid, crate::view::kind(&action));
    }

    fn frame(&self, frames: Frames, pid: usize, kind: &str) {
        if let Some(frames) = frames {
            let state = self.view().with(crate::object! {
                legal_actions: Json::List(Vec::new()),
                ting_options: Json::List(Vec::new()),
            });
            frames.push(crate::object! {state: state, pid: pid, type: kind});
        }
    }

    fn choose(&mut self, pid: usize, legal: &[Action], model: Option<&Model>) -> Action {
        let picked = match model.filter(|_| self.advanced[pid] && !self.degraded[pid]) {
            Some(model) => model.choose(&self.table, pid, legal),
            None => {
                self.degraded[pid] |= self.advanced[pid];
                greedy::choose(&self.table, pid, legal)
            }
        };
        legal[picked].clone()
    }

    /// Play the opponents, and moves that leave the player no choice, up to a real choice.
    fn advance(&mut self, model: Option<&Model>, mut frames: Frames) {
        while !self.table.hand.done {
            if self.table.hand.phase == Phase::Reaction {
                // Opponents and forced passes must not wait behind the player's decision.
                let next = self.table.hand.pending().into_iter().find_map(|pid| {
                    let legal = self.table.hand.legal(pid);
                    (pid != HUMAN || legal == [Action::Pass]).then_some((pid, legal))
                });
                let Some((pid, legal)) = next else { return };
                let action = if legal == [Action::Pass] {
                    Action::Pass
                } else {
                    self.choose(pid, &legal, model)
                };
                self.apply(pid, action, frames.as_deref_mut());
                continue;
            }
            let pid = self.table.hand.turn;
            let legal = self.table.hand.legal(pid);
            // A ready seat can only throw what it drew, unless it wins with it.
            let forced = self.table.hand.players[pid].ready.is_some()
                && matches!(legal[..], [Action::Discard { drawn: true, .. }])
                && (pid != HUMAN || self.auto_discard);
            let action = if forced {
                legal[0].clone()
            } else if pid == HUMAN {
                return;
            } else {
                let action = self.choose(pid, &legal, model);
                self.frame(frames.as_deref_mut(), pid, "THINK");
                action
            };
            self.apply(pid, action, frames.as_deref_mut());
        }
        self.settle(frames);
    }

    fn settle(&mut self, frames: Frames) {
        if self.settlement.is_some() {
            return;
        }
        let winner = self.table.hand.won.map(|w| w.pid);
        if let Some(frames) = frames {
            // The last move may already have shown the end.
            let last = frames.last().and_then(|f| f.get("state")?.get("done"));
            if last != Some(&Json::Bool(true)) {
                let kind = if winner.is_some() { "HU" } else { "DRAW_GAME" };
                self.frame(Some(frames), winner.unwrap_or(0), kind);
            }
        }
        let items = self.table.awards(&self.settings).unwrap();
        let payments = self.table.settle(&items, &self.settings).unwrap();
        for (total, paid) in self.totals.iter_mut().zip(payments) {
            *total += paid;
        }
        self.settlement = Some(Settlement { items, payments });
    }
}
