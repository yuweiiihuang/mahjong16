//! What the player may see of a table, in the shape the page reads from the Python server.

use mahjong16_engine::hand::{
    open_waits, Action, Discard, FlowerWin, Hand, Meld, Phase, Player, SEATS,
};
use mahjong16_engine::score::{Kind, KEYS};

use crate::json::Json;
use crate::object;
use crate::session::{Event, Session, Step, HUMAN};
use crate::table::label;

const WINDS: [&str; SEATS] = ["E", "S", "W", "N"];

pub fn kind(action: &Action) -> &'static str {
    match action {
        Action::Pass => "PASS",
        Action::Win => "HU",
        Action::Discard { .. } => "DISCARD",
        Action::Ready { .. } => "TING",
        Action::Chi(_) => "CHI",
        Action::Pong => "PONG",
        Action::Gang => "GANG",
        Action::Angang(_) => "ANGANG",
        Action::Kakan(_) => "KAKAN",
    }
}

fn source(drawn: bool) -> &'static str {
    if drawn {
        "drawn"
    } else {
        "hand"
    }
}

fn show(action: &Action, turn: bool) -> Json {
    let shown = object! {type: kind(action)};
    shown.with(match action {
        Action::Win if turn => object! {source: "TSUMO"},
        Action::Discard { tile, drawn } => object! {tile: *tile, from: source(*drawn)},
        Action::Ready { tile, drawn, waits } => {
            object! {tile: *tile, from: source(*drawn), waits: &waits[..]}
        }
        Action::Chi(pair) => object! {use: *pair},
        Action::Angang(tile) | Action::Kakan(tile) => object! {tile: *tile},
        _ => object! {},
    })
}

fn seat_winds(order: &[usize; SEATS]) -> [&'static str; SEATS] {
    std::array::from_fn(|pid| WINDS[order.iter().position(|&p| p == pid).unwrap()])
}

fn show_all(actions: &[Action], turn: bool) -> Json {
    Json::List(actions.iter().map(|a| show(a, turn)).collect())
}

fn melds(player: &Player, hide: bool) -> Json {
    let show = |meld: &Meld| {
        let name = match meld.kind {
            Kind::Chi => "CHI",
            Kind::Pong => "PONG",
            Kind::Gang => "GANG",
            Kind::Angang => "ANGANG",
            Kind::Kakan => "KAKAN",
        };
        let tiles = if hide && meld.kind == Kind::Angang {
            Json::from([None::<u8>; 4])
        } else {
            Json::from(&meld.tiles[..])
        };
        object! {type: name, tiles: tiles, from_pid: meld.from}
    };
    Json::List(player.melds.iter().map(show).collect())
}

fn last_discard(last: Discard, robbing: bool) -> Json {
    let shown = object! {pid: last.pid, tile: last.tile};
    if robbing {
        shown
    } else {
        shown.with(object! {from: source(last.drawn)})
    }
}

/// A past move. Other seats' concealed kongs and declared waits stay hidden.
fn event(event: &Event) -> Json {
    match event {
        Event::Claim(claim) => show(&claim.action, false)
            .with(object! {pid: claim.pid, tile: claim.tile, from_pid: claim.from}),
        Event::Move(pid, action) => {
            let shown = match action {
                Action::Angang(_) if *pid != HUMAN => object! {type: "ANGANG"},
                Action::Ready { tile, drawn, .. } if *pid != HUMAN => {
                    object! {type: "TING", tile: *tile, from: source(*drawn)}
                }
                _ => show(action, true),
            };
            shown.with(object! {pid: *pid})
        }
    }
}

/// Only types the player may choose now, and only those that let a win go.
fn blocks_win(hand: &Hand, legal: &[Action]) -> Vec<&'static str> {
    let mut blocks = Vec::new();
    for action in legal {
        if !blocks.contains(&kind(action)) && hand.gives_up_win(HUMAN, action, legal) {
            blocks.push(kind(action));
        }
    }
    blocks
}

impl Session {
    pub fn view(&self) -> Json {
        let hand = &self.table.hand;
        let me = &hand.players[HUMAN];
        let turn = hand.phase == Phase::Turn;
        let legal = hand.legal(HUMAN);
        let live = hand.live(HUMAN);
        let waits = |tiles: &[u8]| {
            let own = |tile: u8| {
                me.hand
                    .iter()
                    .chain(&me.drawn)
                    .filter(|&&t| t == tile)
                    .count()
            };
            let show = |&tile: &u8| {
                let unseen = live[tile as usize].saturating_sub(own(tile) as u8);
                object! {tile: tile, unseen: unseen}
            };
            Json::List(tiles.iter().map(show).collect())
        };
        let ting = legal.iter().filter_map(|action| match action {
            Action::Ready {
                tile,
                drawn,
                waits: w,
            } => Some(object! {tile: *tile, from: source(*drawn), waits: waits(w)}),
            _ => None,
        });
        let ready = !hand.done && (me.ready.is_some() || me.drawn.is_none());
        let each = |show: &dyn Fn(usize, &Player) -> Json| {
            Json::List(
                (0..SEATS)
                    .map(|pid| show(pid, &hand.players[pid]))
                    .collect(),
            )
        };
        let hidden = |pid: usize| pid != HUMAN && !hand.done;
        let level = |advanced: bool| if advanced { "advanced" } else { "standard" };
        let start = self.start.as_ref();
        let view = object! {
            player: HUMAN,
            phase: match hand.phase {
                Phase::Turn => "TURN",
                Phase::Reaction => "REACTION",
                Phase::Done => "DONE",
            },
            hand: &me.hand[..],
            drawn: me.drawn,
            flowers: &me.flowers[..],
            melds: melds(me, false),
            declared_ting: me.ready.is_some(),
            blocked_discards: &me.locked[..],
            win_blocked: me.win_blocked,
            blocks_win: blocks_win(hand, &legal),
            melds_all: each(&|pid, p| melds(p, hidden(pid))),
            rivers: each(&|_, p| p.river.iter().map(|r| r.0).collect::<Vec<_>>().into()),
            rivers_from_drawn: each(&|_, p| p.river.iter().map(|r| r.1).collect::<Vec<_>>().into()),
            n_remaining: hand.wall.len(),
            last_discard: hand.last.map(|last| last_discard(last, hand.robbing)),
            legal_actions: show_all(&legal, turn),
            auto_ting_discard: self.auto_discard,
            waiting: false,
            seat_ids: [0u8, 1, 2, 3],
            ai_hand_levels: self.advanced.map(level),
            ai_levels: self.next_advanced.map(level),
            ai_degraded: self.degraded,
            ai_failure_reasons: self.degraded.map(|d| d.then_some("unavailable")),
            ai_editable: true,
            ai_pending: false,
            reaction_choice: hand.answers[HUMAN].as_ref().map(|a| show(a, false)),
            reaction_actions: show_all(&hand.reactions(HUMAN), false),
            // Who may answer a discard is private; only a seat on its turn is public.
            actor: (turn && !hand.done).then_some(hand.turn),
            done: hand.done,
            winner: hand.won.map(|w| w.pid),
            win_source: hand.won.map(|w| if w.payer.is_some() { "RON" } else { "TSUMO" }),
            dealer: hand.dealer,
            opener: self.table.opener,
            dice: start.map(|s| s.dice),
            events: Json::List(self.events.iter().map(event).collect()),
            round: start.map_or(0, |s| s.round),
            quan_feng: WINDS[self.table.round_wind as usize],
            jang_count: start.map_or(0, |s| s.jang),
            seat_winds: seat_winds(&hand.order),
            seating_order: hand.order,
            dealer_streak: self.table.streak,
            totals: self.totals,
            settlement: self.settled(),
            remaining: hand.wall.len().saturating_sub(hand.reserved()),
            players: each(&|pid, p| object! {
                count: p.hand.len() + p.drawn.is_some() as usize,
                has_drawn: p.drawn.is_some(),
                flowers: &p.flowers[..],
                melds: melds(p, hidden(pid)),
                ting: p.ready.is_some(),
            }),
            ting_options: Json::List(ting.collect()),
            ting_waits: if ready { waits(&open_waits(&me.hand, &me.melds)) } else { waits(&[]) },
        };
        if self.waiting() {
            // Nothing is dealt yet, and seats are drawn with the first hand.
            return view.with(object! {
                waiting: true,
                seat_winds: [None::<u8>; SEATS],
                dealer: None::<u8>,
                opener: None::<u8>,
                actor: None::<u8>,
                legal_actions: show_all(&[], false),
            });
        }
        if hand.done {
            view.with(self.revealed())
        } else {
            view
        }
    }

    /// The deal and every action with nothing hidden. Only for a report the player sends.
    pub fn record(&self) -> Json {
        let Some(start) = &self.start else {
            return Json::Null;
        };
        let step = |s: &Step| object! {pid: s.pid, action: show(&s.action, s.turn)};
        object! {
            setup: object! {
                wall: &start.wall[..],
                seat_winds: seat_winds(&start.order),
                opener_pid: start.opener(),
                dice: start.dice,
                dealer_pid: start.dealer,
                quan_feng: WINDS[start.round_wind as usize],
                dealer_streak: start.streak,
            },
            steps: Json::List(self.steps.iter().map(step).collect()),
        }
    }

    /// Every hand, once it is over.
    fn revealed(&self) -> Json {
        let hand = &self.table.hand;
        let show = |p: &Player| {
            object! {
                hand: &p.hand[..], drawn: p.drawn, melds: melds(p, false), flowers: &p.flowers[..],
            }
        };
        let shown = object! {
            final_hands: Json::List(hand.players.iter().map(show).collect()),
            win_tile: hand.won.map(|w| w.tile),
        };
        let Some(won) = hand.won else { return shown };
        let winner = &hand.players[won.pid];
        let mut tiles = if won.flower.is_some() {
            winner.flowers.clone()
        } else {
            winner.hand.clone()
        };
        tiles.sort();
        if won.flower.is_none() || !tiles.contains(&won.tile) {
            tiles.push(won.tile);
        }
        shown.with(object! {winning_hand: tiles})
    }

    fn settled(&self) -> Json {
        let Some(settlement) = &self.settlement else {
            return Json::Null;
        };
        let items = settlement.items.iter().map(|item| {
            let key = KEYS[item.award as usize];
            object! {
                key: key, label: label(key),
                base: item.base, count: item.count, points: item.base * item.count,
            }
        });
        let won = self.table.hand.won;
        object! {
            tai: settlement.items.iter().map(|i| i.base * i.count).sum::<i64>(),
            breakdown: Json::List(items.collect()),
            payments: settlement.payments,
            base_points: self.settings.base,
            tai_points: self.settings.per_tai,
            tai_cap: self.settings.cap,
            payer: won.and_then(|w| w.payer),
            flower_win_type: won.and_then(|w| w.flower).map(|f| match f {
                FlowerWin::BaXian => "ba_xian",
                FlowerWin::QiQiangYi => "qi_qiang_yi",
            }),
        }
    }
}
