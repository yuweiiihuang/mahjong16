//! The advanced opponent of `bots/neural.py`: one small transformer, without search.
//!
//! It reads only what the seat can see and must rank actions as the Python version does.

use std::collections::HashMap;

use mahjong16_engine::hand::{Action, Phase, SEATS};
use mahjong16_engine::score::Kind;

use crate::table::Table;

const WIDTH: usize = 128;
const HEADS: usize = 4;
const HEAD: usize = WIDTH / HEADS;
const LAYERS: usize = 3;
const TOKENS: usize = 1 + 34 + SEATS;
const FAR: u8 = 99;
/// Meld counts 0-5, each without and with a pair.
type Part = [[u8; 2]; 6];

/// `out = weight * x + bias`. Weights are kept by input, so each step adds one scaled column.
struct Linear {
    inputs: usize,
    outputs: usize,
    columns: Vec<f32>,
    bias: Vec<f32>,
}

impl Linear {
    fn new(weight: &[f32], bias: &[f32]) -> Linear {
        let outputs = bias.len();
        let inputs = weight.len() / outputs;
        let mut columns = vec![0.0; weight.len()];
        for o in 0..outputs {
            for i in 0..inputs {
                columns[i * outputs + o] = weight[o * inputs + i];
            }
        }
        Linear {
            inputs,
            outputs,
            columns,
            bias: bias.to_vec(),
        }
    }

    fn run(&self, x: &[f32]) -> Vec<f32> {
        let mut out = Vec::with_capacity(x.len() / self.inputs * self.outputs);
        for row in x.chunks_exact(self.inputs) {
            let start = out.len();
            out.extend_from_slice(&self.bias);
            let y = &mut out[start..];
            // Four columns at a time keeps more of the work in registers.
            for (xs, block) in row.chunks(4).zip(self.columns.chunks(4 * self.outputs)) {
                if xs.iter().all(|&v| v == 0.0) {
                    continue;
                }
                if let &[a, b, c, d] = xs {
                    let (ca, rest) = block.split_at(self.outputs);
                    let (cb, rest) = rest.split_at(self.outputs);
                    let (cc, cd) = rest.split_at(self.outputs);
                    for ((((y, ca), cb), cc), cd) in y.iter_mut().zip(ca).zip(cb).zip(cc).zip(cd) {
                        *y += a * ca + b * cb + c * cc + d * cd;
                    }
                } else {
                    for (v, column) in xs.iter().zip(block.chunks_exact(self.outputs)) {
                        for (y, w) in y.iter_mut().zip(column) {
                            *y += v * w;
                        }
                    }
                }
            }
        }
        out
    }
}

struct Norm {
    scale: Vec<f32>,
    bias: Vec<f32>,
}

impl Norm {
    fn run(&self, x: &[f32]) -> Vec<f32> {
        let mut out = x.to_vec();
        for row in out.chunks_exact_mut(WIDTH) {
            let mean = row.iter().sum::<f32>() / WIDTH as f32;
            row.iter_mut().for_each(|v| *v -= mean);
            let spread = row.iter().map(|v| v * v).sum::<f32>() / WIDTH as f32;
            let scale = (spread + 1e-5).sqrt();
            for ((v, s), b) in row.iter_mut().zip(&self.scale).zip(&self.bias) {
                *v = *v / scale * s + b;
            }
        }
        out
    }
}

struct Attention {
    query: Linear,
    key: Linear,
    value: Linear,
    out: Linear,
}

impl Attention {
    fn run(&self, query: &[f32], memory: &[f32]) -> Vec<f32> {
        let (q, k, v) = (
            self.query.run(query),
            self.key.run(memory),
            self.value.run(memory),
        );
        let mut joined = vec![0.0; query.len()];
        let mut share = vec![0.0f32; memory.len() / WIDTH];
        for (q, out) in q.chunks_exact(WIDTH).zip(joined.chunks_exact_mut(WIDTH)) {
            for head in 0..HEADS {
                let part = head * HEAD..(head + 1) * HEAD;
                let q = &q[part.clone()];
                for (s, k) in share.iter_mut().zip(k.chunks_exact(WIDTH)) {
                    *s = dot(q, &k[part.clone()]) / (HEAD as f32).sqrt();
                }
                let top = share.iter().copied().fold(f32::MIN, f32::max);
                share.iter_mut().for_each(|s| *s = (*s - top).exp());
                let total: f32 = share.iter().sum();
                let out = &mut out[part.clone()];
                for (s, v) in share.iter().zip(v.chunks_exact(WIDTH)) {
                    let s = s / total;
                    for (o, v) in out.iter_mut().zip(&v[part.clone()]) {
                        *o += s * v;
                    }
                }
            }
        }
        self.out.run(&joined)
    }
}

/// Four running sums, so the compiler may use vector instructions.
fn dot(a: &[f32], b: &[f32]) -> f32 {
    let mut sums = [0.0f32; 4];
    for (a, b) in a.chunks_exact(4).zip(b.chunks_exact(4)) {
        for i in 0..4 {
            sums[i] += a[i] * b[i];
        }
    }
    sums.iter().sum()
}

fn add(x: &mut [f32], more: &[f32]) {
    x.iter_mut().zip(more).for_each(|(x, m)| *x += m);
}

struct Feed(Linear, Linear);

impl Feed {
    fn run(&self, x: &[f32]) -> Vec<f32> {
        let mut inner = self.0.run(x);
        inner.iter_mut().for_each(|v| *v = v.max(0.0));
        self.1.run(&inner)
    }
}

struct Layer {
    norm1: Norm,
    attention: Attention,
    norm2: Norm,
    feed: Feed,
}

pub struct Model {
    suit: Vec<u8>,
    honor: Vec<u8>,
    global: Linear,
    tiles: Linear,
    seats: Linear,
    /// Added to each tile token, then to each seat token.
    tile_bias: Vec<f32>,
    seat_bias: Vec<f32>,
    layers: Vec<Layer>,
    norm: Norm,
    action: Linear,
    query_norm: Norm,
    attention: Attention,
    action_norm: Norm,
    action_feed: Feed,
    policy: Linear,
}

impl Model {
    /// Read the block written by `tools/pack_model.py`. None when it is not usable.
    pub fn load(block: &[u8]) -> Option<Model> {
        let mut rest = block.strip_prefix(b"M16N")?;
        let mut take = |n: usize| {
            let (head, tail) = rest.split_at_checked(n)?;
            rest = tail;
            Some(head)
        };
        let number = |b: &[u8]| u32::from_le_bytes(b.try_into().unwrap()) as usize;
        let mut floats: HashMap<String, Vec<f32>> = HashMap::new();
        let mut bytes: HashMap<String, Vec<u8>> = HashMap::new();
        for _ in 0..number(take(4)?) {
            let length = number(take(4)?);
            let name = String::from_utf8(take(length)?.to_vec()).ok()?;
            let small = number(take(4)?) == 1;
            let length = number(take(4)?);
            let data = take(length)?;
            if small {
                bytes.insert(name, data.to_vec());
            } else {
                let data = data
                    .chunks_exact(4)
                    .map(|b| f32::from_le_bytes(b.try_into().unwrap()))
                    .collect();
                floats.insert(name, data);
            }
        }
        let get = |name: String| floats.get(&name);
        let linear = |name: &str| {
            Some(Linear::new(
                get(format!("{name}.weight"))?,
                get(format!("{name}.bias"))?,
            ))
        };
        let norm = |name: &str| {
            Some(Norm {
                scale: get(format!("{name}.weight"))?.clone(),
                bias: get(format!("{name}.bias"))?.clone(),
            })
        };
        let attention = |name: &str| {
            let weight = get(format!("{name}.in_proj_weight"))?;
            let bias = get(format!("{name}.in_proj_bias"))?;
            let part = |i: usize| {
                Linear::new(
                    &weight[i * WIDTH * WIDTH..(i + 1) * WIDTH * WIDTH],
                    &bias[i * WIDTH..(i + 1) * WIDTH],
                )
            };
            Some(Attention {
                query: part(0),
                key: part(1),
                value: part(2),
                out: linear(&format!("{name}.out_proj"))?,
            })
        };
        let row = |name: &str, i: usize| {
            Some(&get(format!("{name}.weight"))?[i * WIDTH..(i + 1) * WIDTH])
        };
        let mut tile_bias = Vec::with_capacity(34 * WIDTH);
        for tile in 0..34 {
            let rank = if tile < 27 { tile % 9 + 1 } else { 0 };
            let (id, suit, rank) = (
                row("tile_id", tile)?,
                row("suit", tile / 9)?,
                row("rank", rank)?,
            );
            tile_bias.extend((0..WIDTH).map(|i| id[i] + suit[i] + rank[i]));
        }
        let layers = (0..LAYERS)
            .map(|i| {
                let name = format!("state.layers.{i}");
                Some(Layer {
                    norm1: norm(&format!("{name}.norm1"))?,
                    attention: attention(&format!("{name}.self_attn"))?,
                    norm2: norm(&format!("{name}.norm2"))?,
                    feed: Feed(
                        linear(&format!("{name}.linear1"))?,
                        linear(&format!("{name}.linear2"))?,
                    ),
                })
            })
            .collect::<Option<_>>()?;
        Some(Model {
            suit: bytes.remove("table_suit")?,
            honor: bytes.remove("table_honor")?,
            global: linear("global_state")?,
            tiles: linear("tiles")?,
            seats: linear("seats")?,
            tile_bias,
            seat_bias: get("seat_id.weight".into())?.clone(),
            layers,
            norm: norm("state.norm")?,
            action: linear("action")?,
            query_norm: norm("query_norm")?,
            attention: attention("attention")?,
            action_norm: norm("action_ff.0")?,
            action_feed: Feed(linear("action_ff.1")?, linear("action_ff.3")?),
            policy: linear("policy")?,
        })
    }

    /// The index of the best-scored legal action; the first of equal ones.
    pub fn choose(&self, table: &Table, pid: usize, legal: &[Action]) -> usize {
        // Two copies of a tile give the same action twice.
        let mut kept: Vec<usize> = Vec::new();
        for (i, action) in legal.iter().enumerate() {
            if !kept.iter().any(|&k| legal[k] == *action) {
                kept.push(i);
            }
        }
        if kept.len() == 1 {
            return kept[0];
        }
        let actions: Vec<&Action> = kept.iter().map(|&i| &legal[i]).collect();
        let scores = self.scores(table, pid, &actions);
        let mut best = 0;
        for i in 1..scores.len() {
            if scores[i] > scores[best] {
                best = i;
            }
        }
        kept[best]
    }

    /// Score each action; only the ranking is meaningful.
    pub fn scores(&self, table: &Table, pid: usize, actions: &[&Action]) -> Vec<f32> {
        let seen = Seen::new(table, pid);
        let memory = self.board(table, pid, &seen);
        let mut encoded = Vec::with_capacity(actions.len() * 126);
        for action in actions {
            self.encode(action, &seen, table.hand.phase == Phase::Turn, &mut encoded);
        }
        let mut x = self.action.run(&encoded);
        let attended = self.attention.run(&self.query_norm.run(&x), &memory);
        add(&mut x, &attended);
        let fed = self.action_feed.run(&self.action_norm.run(&x));
        add(&mut x, &fed);
        self.policy.run(&x)
    }

    /// One table token, 34 tile tokens and four seat tokens.
    fn board(&self, table: &Table, pid: usize, seen: &Seen) -> Vec<f32> {
        let hand = &table.hand;
        let me = &hand.players[pid];
        let origin = hand.order.iter().position(|&p| p == pid).unwrap();
        let last = hand.last;
        let one = |on: bool| on as u8 as f32;

        let mut facts = vec![
            one(hand.phase == Phase::Reaction),
            hand.wall.len() as f32 / 144.0,
        ];
        facts.extend((0..4).map(|w| one(w == table.round_wind as usize)));
        facts.extend((0..4).map(|w| one(w == origin)));
        facts.push(table.streak as f32 / 10.0);
        facts.extend((0..4).map(|s| one(last.is_some_and(|l| l.pid == seen.seats[s]))));

        let mut tiles = vec![0.0f32; 34 * 28];
        let mut put = |tile: u8, column: usize| tiles[tile as usize * 28 + column] += 0.25;
        me.hand.iter().for_each(|&t| put(t, 0));
        me.drawn.iter().for_each(|&t| put(t, 1));
        me.locked.iter().for_each(|&t| put(t, 2));
        for (s, &seat) in seen.seats.iter().enumerate() {
            let player = &hand.players[seat];
            player.river.iter().for_each(|&(t, _)| put(t, 3 + s));
            for meld in player.melds.iter().filter(|m| shown(m.kind, seat == pid)) {
                let column = 7 + s * 5 + meld.kind as usize;
                meld.tiles.iter().for_each(|&t| put(t, column));
            }
        }
        last.iter().for_each(|l| put(l.tile, 27));

        let mut seats = vec![0.0f32; SEATS * 17];
        for (row, &seat) in seats.chunks_exact_mut(17).zip(&seen.seats) {
            let player = &hand.players[seat];
            player
                .flowers
                .iter()
                .for_each(|&f| row[f as usize - 34] += 0.25);
            let held = player.hand.len() + player.drawn.is_some() as usize;
            row[8] = held as f32 / 17.0;
            row[9] = one(player.drawn.is_some());
            row[10] = one(player.ready.is_some());
            row[11] = one(seat == hand.dealer);
            for meld in player.melds.iter().filter(|m| !shown(m.kind, seat == pid)) {
                row[12 + meld.kind as usize] += 1.0;
            }
        }

        let mut x = Vec::with_capacity(TOKENS * WIDTH);
        x.extend(self.global.run(&facts));
        x.extend(self.tiles.run(&tiles));
        x.extend(self.seats.run(&seats));
        add(&mut x[WIDTH..35 * WIDTH], &self.tile_bias);
        add(&mut x[35 * WIDTH..], &self.seat_bias);
        for layer in &self.layers {
            let normed = layer.norm1.run(&x);
            let attended = layer.attention.run(&normed, &normed);
            add(&mut x, &attended);
            let fed = layer.feed.run(&layer.norm2.run(&x));
            add(&mut x, &fed);
        }
        self.norm.run(&x)
    }

    fn encode(&self, action: &Action, seen: &Seen, turn: bool, out: &mut Vec<f32>) {
        let mut row = [0.0f32; 126];
        // The hand left by the action. PONG and GANG keep their copies here, as in training.
        let mut left = seen.held;
        let mut remove = |tile: u8, copies: u8| {
            let n = &mut left[tile as usize];
            *n = n.saturating_sub(copies);
        };
        let mut melds = seen.melds;
        match *action {
            Action::Discard { tile, drawn } | Action::Ready { tile, drawn, .. } => {
                row[matches!(action, Action::Ready { .. }) as usize] = 1.0;
                row[9 + tile as usize] = 0.25;
                row[77 + drawn as usize] = 1.0;
                remove(tile, 1);
            }
            Action::Win => {
                row[2] = 1.0;
                row[79] = turn as u8 as f32;
            }
            Action::Pass => row[3] = 1.0,
            Action::Chi(pair) => {
                row[4] = 1.0;
                for tile in pair {
                    row[43 + tile as usize] += 0.25;
                    remove(tile, 1);
                }
                melds += 1;
            }
            Action::Pong => {
                row[5] = 1.0;
                melds += 1;
            }
            Action::Gang => {
                row[6] = 1.0;
                melds += 1;
            }
            Action::Angang(tile) => {
                row[7] = 1.0;
                row[9 + tile as usize] = 0.25;
                remove(tile, 4);
                melds += 1;
            }
            Action::Kakan(tile) => {
                row[8] = 1.0;
                row[9 + tile as usize] = 0.25;
                remove(tile, 1);
            }
        }
        let (now, after) = self.missing(&left, 5usize.saturating_sub(melds));
        row[82 + now.min(8) as usize] = 1.0;
        let mut total = 0;
        for tile in 0..34 {
            if after[tile] < now {
                total += seen.unseen[tile];
                row[92 + tile] = seen.unseen[tile] as f32 / 4.0;
            }
        }
        row[91] = total as f32 / 20.0;
        out.extend(row);
    }

    fn part(&self, suit: usize, code: usize) -> Part {
        let table = if suit < 3 { &self.suit } else { &self.honor };
        let row = &table[code * 12..code * 12 + 12];
        std::array::from_fn(|m| [row[2 * m], row[2 * m + 1]])
    }

    /// Tiles still needed to win, now and after adding one of each tile.
    fn missing(&self, left: &[u8; 34], need: usize) -> (u8, [u8; 34]) {
        let group = |s: usize| s * 9..(s * 9 + 9).min(34);
        let codes: [usize; 4] = std::array::from_fn(|s| {
            left[group(s)]
                .iter()
                .fold(0, |code, &n| code * 5 + n as usize)
        });
        let parts: [Part; 4] = std::array::from_fn(|s| self.part(s, codes[s]));
        let halves = [merge(&parts[0], &parts[1]), merge(&parts[2], &parts[3])];
        let now = complete(&halves[0], &halves[1], need);
        let mut after = [now; 34];
        for s in 0..4 {
            let mut place = 1;
            for tile in group(s).rev() {
                if left[tile] < 4 {
                    let grown = merge(&self.part(s, codes[s] + place), &parts[s ^ 1]);
                    after[tile] = complete(&grown, &halves[1 - s / 2], need);
                }
                place *= 5;
            }
        }
        (now, after)
    }
}

/// Another seat's concealed kong shows no tiles.
fn shown(kind: Kind, own: bool) -> bool {
    own || kind != Kind::Angang
}

/// What the seat holds and what it can still draw.
struct Seen {
    /// Seats from this one, in playing order.
    seats: [usize; SEATS],
    held: [u8; 34],
    unseen: [u8; 34],
    melds: usize,
}

impl Seen {
    fn new(table: &Table, pid: usize) -> Seen {
        let hand = &table.hand;
        let me = &hand.players[pid];
        let origin = hand.order.iter().position(|&p| p == pid).unwrap();
        let mut held = [0u8; 34];
        for tile in me.hand.iter().copied().chain(me.drawn) {
            held[tile as usize] += 1;
        }
        let mut seen = held;
        for (seat, player) in hand.players.iter().enumerate() {
            player
                .river
                .iter()
                .for_each(|&(t, _)| seen[t as usize] += 1);
            for meld in player.melds.iter().filter(|m| shown(m.kind, seat == pid)) {
                meld.tiles.iter().for_each(|&t| seen[t as usize] += 1);
            }
        }
        Seen {
            seats: std::array::from_fn(|i| hand.order[(origin + i) % SEATS]),
            held,
            unseen: seen.map(|n| 4u8.saturating_sub(n)),
            melds: me.melds.len(),
        }
    }
}

/// Tiles needed by two disjoint groups together, for each count of melds.
fn merge(a: &Part, b: &Part) -> Part {
    let mut out = [[FAR; 2]; 6];
    for melds in 0..6 {
        for left in 0..=melds {
            let (x, y) = (a[left], b[melds - left]);
            let best = &mut out[melds];
            best[0] = best[0].min(x[0] + y[0]);
            best[1] = best[1].min((x[1] + y[0]).min(x[0] + y[1]));
        }
    }
    out
}

/// Tiles needed for exactly `need` melds and one pair across two groups.
fn complete(a: &Part, b: &Part, need: usize) -> u8 {
    (0..=need)
        .map(|m| (a[m][1] + b[need - m][0]).min(a[m][0] + b[need - m][1]))
        .min()
        .unwrap()
        .min(FAR)
}
