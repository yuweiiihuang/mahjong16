//! One hand with the public facts around it: seats, dealer, winds and streak.

use mahjong16_engine::hand::{Action, FlowerWin, Hand, Rules, SEATS};
use mahjong16_engine::payments::{payments, Stakes, Win as Paid};
use mahjong16_engine::score::{score, Award, Facts, Item, Kind, Ready, Win, KEYS};

pub struct Table {
    pub hand: Hand,
    /// Wall opener of this hand, east for 門風.
    pub opener: usize,
    /// 圈風, 0-3 for east, south, west, north.
    pub round_wind: u8,
    pub streak: u32,
}

/// What a table plays by, settled before its first hand.
#[derive(Clone)]
pub struct Settings {
    pub rules: Rules,
    /// Whether the wall holds the eight flowers.
    pub flowers: bool,
    pub base: i64,
    pub per_tai: i64,
    pub cap: Option<i64>,
    /// The tai for each award, in `KEYS` order.
    pub values: Vec<i64>,
}

/// The defaults, as `Ruleset()` settles them.
impl Default for Settings {
    fn default() -> Settings {
        Settings {
            rules: Rules {
                allow_chi: true,
                allow_pong: true,
                allow_gang: true,
                allow_hu: true,
                allow_ting: true,
                allow_upstream_gang: false,
                allow_kakan_after_pong: false,
                allow_same_tile_after_chi: false,
                allow_other_end_after_chi: false,
                allow_same_tile_after_pong: false,
                pass_blocks_pong: true,
                allow_open_kong_win: false,
                pass_blocks_wins: true,
                flower_wins: true,
                dead_wall_base: 16,
                dead_wall_grows: false,
            },
            flowers: true,
            base: 100,
            per_tai: 20,
            cap: None,
            values: default_values(),
        }
    }
}

impl Settings {
    /// Read the player's choices, in the order of `DEFAULTS` in www/table-rules.mjs. A cap of 0
    /// is no limit. None when one is out of range.
    pub fn read(numbers: &[i32]) -> Option<Settings> {
        let [base, per_tai, cap, flags @ ..] = numbers else {
            return None;
        };
        let flags: [i32; 11] = flags.try_into().ok()?;
        let valid = (0..=MAX_POINTS).contains(base)
            && (0..=MAX_POINTS).contains(per_tai)
            && (0..=MAX_CAP).contains(cap)
            && flags.iter().all(|flag| (0..=1).contains(flag));
        if !valid {
            return None;
        }
        let [flowers, own_flower_tai, flower_wins, pass_wins, pass_pong, upstream, kakan, open_kong, chi_same, chi_other, pong_same] =
            flags.map(|flag| flag == 1);
        let mut settings = Settings {
            flowers,
            base: *base as i64,
            per_tai: *per_tai as i64,
            cap: (*cap > 0).then_some(*cap as i64),
            ..Settings::default()
        };
        settings.rules = Rules {
            flower_wins: flowers && flower_wins,
            pass_blocks_wins: pass_wins,
            pass_blocks_pong: pass_pong,
            allow_upstream_gang: upstream,
            allow_kakan_after_pong: kakan,
            allow_open_kong_win: open_kong,
            allow_same_tile_after_chi: chi_same,
            allow_other_end_after_chi: chi_other,
            allow_same_tile_after_pong: pong_same,
            ..settings.rules
        };
        if !own_flower_tai {
            settings.values[Award::zheng_hua as usize] = 0;
        }
        Some(settings)
    }

    /// How many tiles a wall holds.
    pub fn wall(&self) -> usize {
        if self.flowers {
            144
        } else {
            136
        }
    }
}

/// `Start::write` keeps points as i32; these keep every total far below that.
const MAX_POINTS: i32 = 10_000;
const MAX_CAP: i32 = 1_000;

/// Read one value from a flat JSON object of the scoring settings.
fn setting(text: &'static str, key: &str) -> &'static str {
    let (_, rest) = text.split_once(&format!("\"{key}\":")).unwrap();
    let end = rest.find([',', '\n', '}']).unwrap();
    rest[..end].trim().trim_matches('"')
}

/// The tai for each award of the default table.
fn default_values() -> Vec<i64> {
    let table = include_str!("../../configs/scoring/profiles/taiwan_base.json");
    let tai = |key: &&str| setting(table, key).parse().unwrap();
    KEYS.iter().map(tai).collect()
}

pub fn label(key: &str) -> &'static str {
    setting(include_str!("../../configs/scoring/labels.json"), key)
}

impl Table {
    /// What the winner's hand earned.
    pub fn awards(&self, settings: &Settings) -> Result<Vec<Item>, String> {
        let hand = &self.hand;
        let Some(won) = hand.won else {
            return Ok(Vec::new());
        };
        let me = &hand.players[won.pid];
        let seat = |pid: usize| hand.order.iter().position(|&p| p == pid).unwrap();
        let count = |tiles: &[u8]| {
            let mut c = [0; 34];
            tiles.iter().for_each(|&t| c[t as usize] += 1);
            c
        };
        let melds: Vec<(Kind, u8)> = me
            .melds
            .iter()
            .map(|m| (m.kind, *m.tiles.iter().min().unwrap()))
            .collect();
        score(
            &Facts {
                dealer_streak: (won.pid == hand.dealer).then_some(self.streak),
                round_wind: self.round_wind,
                seat_wind: ((seat(won.pid) + SEATS - seat(self.opener)) % SEATS) as u8,
                hand: count(&me.hand),
                tile: won.flower.is_none().then_some(won.tile),
                melds: &melds,
                flowers: me.flowers.iter().fold(0, |bits, f| bits | 1 << (f - 34)),
                win: match (won.flower, won.payer) {
                    (Some(FlowerWin::BaXian), _) => Win::BaXian,
                    (Some(FlowerWin::QiQiangYi), _) => Win::QiQiangYi,
                    (None, None) => Win::Tsumo,
                    _ if won.robbed_kong => Win::RobKong,
                    _ => Win::Ron,
                },
                supplement: won.supplement,
                last_tile: hand.wall.len() == hand.reserved(),
                discards: hand.discards,
                own_discards: me.river.len() as u32,
                calls: hand.players.iter().map(|p| p.melds.len() as u32).sum(),
                from_dealer: won.payer.unwrap_or(won.pid) == hand.dealer,
                ready: me.ready.map(|r| Ready {
                    from_deal: r.from_deal,
                    discards: r.discards,
                    calls: r.calls,
                }),
            },
            &settings.values,
        )
    }

    /// Net points for each seat. None when the amounts are too large to count.
    pub fn settle(&self, awards: &[Item], settings: &Settings) -> Option<[i64; SEATS]> {
        let Some(won) = self.hand.won else {
            return Some([0; SEATS]);
        };
        let paid = Paid {
            winner: won.pid,
            payer: won.payer,
            dealer: self.hand.dealer,
            streak: self.streak,
            tai: awards.iter().map(|i| i.base * i.count).sum(),
        };
        let stakes = Stakes {
            base: settings.base,
            per_tai: settings.per_tai,
            cap: settings.cap,
        };
        payments(&paid, &stakes)
    }
}

/// An action as one number: kind, then its tile or chow pair, then whether it was just drawn.
pub fn code(action: &Action) -> u32 {
    let pack = |kind: u32, a: u8, b: u8| kind | (a as u32) << 4 | (b as u32) << 10;
    match *action {
        Action::Discard { tile, drawn } => pack(0, tile, drawn as u8),
        Action::Ready { tile, drawn, .. } => pack(1, tile, drawn as u8),
        Action::Win => 2,
        Action::Pass => 3,
        Action::Chi([a, b]) => pack(4, a, b),
        Action::Pong => 5,
        Action::Gang => 6,
        Action::Angang(tile) => pack(7, tile, 0),
        Action::Kakan(tile) => pack(8, tile, 0),
    }
}
