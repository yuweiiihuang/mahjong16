//! Python access to `Hand`: actions, states and observations as plain dictionaries.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

use crate::hand::{
    is_flower, open_waits, Action, Claim, Declared, Discard, FlowerWin, Hand, Meld, Phase, Player,
    Rules, Won, SEATS,
};
use crate::python::bad;
use crate::score::Kind;

fn rules(from: &Bound<PyAny>) -> PyResult<Rules> {
    let on = |name: &str| from.getattr(name)?.extract::<bool>();
    Ok(Rules {
        allow_chi: on("allow_chi")?,
        allow_pong: on("allow_pong")?,
        allow_gang: on("allow_gang")?,
        allow_hu: on("allow_hu")?,
        allow_ting: on("allow_ting")?,
        allow_upstream_gang: on("allow_upstream_gang")?,
        allow_kakan_after_pong: on("allow_immediate_kakan_after_pong")?,
        allow_same_tile_after_chi: on("allow_same_tile_discard_after_chi")?,
        allow_other_end_after_chi: on("allow_other_end_discard_after_chi")?,
        allow_same_tile_after_pong: on("allow_same_tile_discard_after_pong")?,
        pass_blocks_pong: on("pass_blocks_pong")?,
        allow_open_kong_win: on("allow_open_kong_draw_win")?,
        pass_blocks_wins: on("pass_blocks_wins")?,
        flower_wins: on("enable_flower_wins")?,
        dead_wall_base: from.getattr("dead_wall_base")?.extract()?,
        dead_wall_grows: from.getattr("dead_wall_mode")?.extract::<String>()? == "gang_plus_one",
    })
}

fn seat(pid: usize) -> PyResult<usize> {
    if pid < SEATS {
        Ok(pid)
    } else {
        Err(bad("seat out of range"))
    }
}

fn seating(order: Vec<usize>) -> PyResult<[usize; SEATS]> {
    let mut sorted = order.clone();
    sorted.sort();
    if sorted != [0, 1, 2, 3] {
        return Err(bad("seating_order must list each seat once"));
    }
    Ok(order.try_into().unwrap())
}

fn tiles(list: Vec<u8>) -> PyResult<Vec<u8>> {
    if list.iter().any(|&t| t >= 42) {
        return Err(bad("tile out of range"));
    }
    Ok(list)
}

fn source(drawn: bool) -> &'static str {
    if drawn {
        "drawn"
    } else {
        "hand"
    }
}

fn kind_name(action: &Action) -> &'static str {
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

fn need<'py, T>(from: &Bound<'py, PyDict>, key: &str) -> PyResult<T>
where
    T: for<'a> FromPyObject<'a, 'py>,
{
    let value = from
        .get_item(key)?
        .ok_or_else(|| bad(format!("missing {key}")))?;
    value.extract().map_err(|_| bad(format!("unusable {key}")))
}

fn read_action(from: &Bound<PyDict>) -> PyResult<Action> {
    let drawn = || -> PyResult<bool> {
        match from.get_item("from")? {
            None => Ok(false),
            Some(_) => match need::<String>(from, "from")?.as_str() {
                "hand" => Ok(false),
                "drawn" => Ok(true),
                _ => Err(bad("a discard comes from 'hand' or 'drawn'")),
            },
        }
    };
    Ok(match need::<String>(from, "type")?.as_str() {
        "PASS" => Action::Pass,
        "HU" => Action::Win,
        "DISCARD" => Action::Discard {
            tile: need(from, "tile")?,
            drawn: drawn()?,
        },
        "TING" => Action::Ready {
            tile: need(from, "tile")?,
            drawn: drawn()?,
            waits: Vec::new(),
        },
        "CHI" => Action::Chi(need(from, "use")?),
        "PONG" => Action::Pong,
        "GANG" => Action::Gang,
        "ANGANG" => Action::Angang(need(from, "tile")?),
        "KAKAN" => Action::Kakan(need(from, "tile")?),
        other => return Err(bad(format!("unknown action {other:?}"))),
    })
}

fn show_action<'py>(py: Python<'py>, action: &Action, turn: bool) -> PyResult<Bound<'py, PyDict>> {
    let shown = PyDict::new(py);
    shown.set_item("type", kind_name(action))?;
    match action {
        Action::Win if turn => shown.set_item("source", "TSUMO")?,
        Action::Discard { tile, drawn } | Action::Ready { tile, drawn, .. } => {
            shown.set_item("tile", tile)?;
            shown.set_item("from", source(*drawn))?;
            if let Action::Ready { waits, .. } = action {
                shown.set_item("waits", list(waits))?;
            }
        }
        Action::Chi(pair) => shown.set_item("use", list(pair))?,
        Action::Angang(tile) | Action::Kakan(tile) => shown.set_item("tile", tile)?,
        _ => {}
    }
    Ok(shown)
}

/// Tiles as numbers; a plain `Vec<u8>` would reach Python as bytes.
fn list(tiles: &[u8]) -> Vec<u32> {
    tiles.iter().map(|&t| t as u32).collect()
}

fn meld_name(kind: Kind) -> &'static str {
    match kind {
        Kind::Chi => "CHI",
        Kind::Pong => "PONG",
        Kind::Gang => "GANG",
        Kind::Angang => "ANGANG",
        Kind::Kakan => "KAKAN",
    }
}

pub fn meld_kind(name: &str) -> PyResult<Kind> {
    [Kind::Chi, Kind::Pong, Kind::Gang, Kind::Angang, Kind::Kakan]
        .into_iter()
        .find(|&kind| meld_name(kind) == name)
        .ok_or_else(|| bad(format!("unknown meld {name:?}")))
}

fn show_melds<'py>(py: Python<'py>, melds: &[Meld], hide: bool) -> PyResult<Bound<'py, PyList>> {
    let shown = PyList::empty(py);
    for meld in melds {
        let one = PyDict::new(py);
        one.set_item("type", meld_name(meld.kind))?;
        if hide && meld.kind == Kind::Angang {
            one.set_item("tiles", [None::<u8>; 4].to_vec())?;
        } else {
            one.set_item("tiles", list(&meld.tiles))?;
        }
        one.set_item("from_pid", meld.from)?;
        shown.append(one)?;
    }
    Ok(shown)
}

fn show_player<'py>(py: Python<'py>, player: &Player) -> PyResult<Bound<'py, PyDict>> {
    let shown = PyDict::new(py);
    shown.set_item("hand", list(&player.hand))?;
    shown.set_item("drawn", player.drawn)?;
    shown.set_item("flowers", list(&player.flowers))?;
    shown.set_item("melds", show_melds(py, &player.melds, false)?)?;
    let (river, drawn): (Vec<u8>, Vec<bool>) = player.river.iter().copied().unzip();
    shown.set_item("river", list(&river))?;
    shown.set_item("river_from_drawn", drawn)?;
    let ready = match player.ready {
        Some(ready) => {
            let one = PyDict::new(py);
            one.set_item("discards", ready.discards)?;
            one.set_item("calls", ready.calls)?;
            one.set_item("from_deal", ready.from_deal)?;
            Some(one)
        }
        None => None,
    };
    shown.set_item("ting", ready)?;
    shown.set_item("dealt_ready", player.dealt_ready)?;
    shown.set_item("locked_discards", list(&player.locked))?;
    shown.set_item("passed_pongs", list(&player.passed_pongs))?;
    shown.set_item("just_ponged", player.just_ponged)?;
    shown.set_item("win_blocked", player.win_blocked)?;
    shown.set_item("lifts_block", player.lifts_block)?;
    Ok(shown)
}

fn read_player(from: &Bound<PyDict>) -> PyResult<Player> {
    let mut melds = Vec::new();
    for meld in need::<Vec<Bound<PyDict>>>(from, "melds")? {
        let tiles = tiles(need(&meld, "tiles")?)?;
        if tiles.is_empty() {
            return Err(bad("empty meld"));
        }
        melds.push(Meld {
            kind: meld_kind(&need::<String>(&meld, "type")?)?,
            tiles,
            from: need(&meld, "from_pid")?,
        });
    }
    let river = tiles(need(from, "river")?)?;
    let drawn: Vec<bool> = need(from, "river_from_drawn")?;
    if river.len() != drawn.len() {
        return Err(bad("river and river_from_drawn must match"));
    }
    let ready = match need::<Option<Bound<PyDict>>>(from, "ting")? {
        Some(ready) => Some(Declared {
            discards: need(&ready, "discards")?,
            calls: need(&ready, "calls")?,
            from_deal: need(&ready, "from_deal")?,
        }),
        None => None,
    };
    let held = tiles(need(from, "hand")?)?;
    let own: Option<u8> = need(from, "drawn")?;
    if held.iter().copied().chain(own).any(is_flower) {
        return Err(bad("flowers belong in flowers, not in the hand"));
    }
    Ok(Player {
        hand: held,
        drawn: own,
        flowers: tiles(need(from, "flowers")?)?,
        melds,
        river: river.into_iter().zip(drawn).collect(),
        ready,
        dealt_ready: need(from, "dealt_ready")?,
        locked: tiles(need(from, "locked_discards")?)?,
        passed_pongs: tiles(need(from, "passed_pongs")?)?,
        just_ponged: need(from, "just_ponged")?,
        win_blocked: need(from, "win_blocked")?,
        lifts_block: need(from, "lifts_block")?,
    })
}

fn phase_name(phase: Phase) -> &'static str {
    match phase {
        Phase::Turn => "TURN",
        Phase::Reaction => "REACTION",
        Phase::Done => "DONE",
    }
}

fn show_last<'py>(
    py: Python<'py>,
    last: Option<Discard>,
    robbing: bool,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let Some(last) = last else { return Ok(None) };
    let shown = PyDict::new(py);
    shown.set_item("pid", last.pid)?;
    shown.set_item("tile", last.tile)?;
    if !robbing {
        shown.set_item("from", source(last.drawn))?;
    }
    Ok(Some(shown))
}

/// One hand of play. It owns every tile and refuses any action that `legal_actions` does not list.
#[pyclass(name = "Hand", module = "mahjong16_engine")]
#[derive(Clone)]
pub struct PyHand(Hand);

#[pymethods]
impl PyHand {
    /// Deal from a shuffled wall: draws take its last tile and replacements its first.
    #[new]
    fn new(
        rules_from: &Bound<PyAny>,
        wall: Vec<u8>,
        seating_order: Vec<usize>,
        dealer: usize,
    ) -> PyResult<Self> {
        let rules = rules(rules_from)?;
        let with_flowers = rules_from.getattr("include_flowers")?.extract()?;
        let mut sorted = wall.clone();
        sorted.sort();
        let kinds = (0..34).flat_map(|t| [t; 4]);
        let flowers = (34..42u8).filter(|_| with_flowers);
        if !sorted.into_iter().eq(kinds.chain(flowers)) {
            return Err(bad("the wall must hold every tile exactly once"));
        }
        let order = seating(seating_order)?;
        Ok(PyHand(Hand::deal(rules, wall, order, seat(dealer)?)))
    }

    /// Rebuild a hand from `state()`, or from a position written by hand.
    #[staticmethod]
    fn load(rules_from: &Bound<PyAny>, state: &Bound<PyDict>) -> PyResult<Self> {
        let players: Vec<Bound<PyDict>> = need(state, "players")?;
        let players: Vec<Player> = players.iter().map(read_player).collect::<PyResult<_>>()?;
        let answers: Vec<Option<Bound<PyDict>>> = need(state, "responses")?;
        let answers: Vec<Option<Action>> = answers
            .iter()
            .map(|a| a.as_ref().map(read_action).transpose())
            .collect::<PyResult<_>>()?;
        let phase = match need::<String>(state, "phase")?.as_str() {
            "TURN" => Phase::Turn,
            "REACTION" => Phase::Reaction,
            "DONE" => Phase::Done,
            _ => return Err(bad("unknown phase")),
        };
        let robbing: bool = need(state, "robbing_kong")?;
        let last = match need::<Option<Bound<PyDict>>>(state, "last_discard")? {
            Some(last) => Some(Discard {
                pid: seat(need(&last, "pid")?)?,
                tile: need(&last, "tile")?,
                drawn: !robbing && need::<String>(&last, "from")? == "drawn",
            }),
            None => None,
        };
        if phase == Phase::Reaction && last.is_none() {
            return Err(bad("a reaction window needs last_discard"));
        }
        let won = match need::<Option<Bound<PyDict>>>(state, "win")? {
            Some(won) => Some(Won {
                pid: seat(need(&won, "winner")?)?,
                payer: need(&won, "payer")?,
                tile: need(&won, "tile")?,
                flower: match need::<Option<String>>(&won, "flower")?.as_deref() {
                    None => None,
                    Some("ba_xian") => Some(FlowerWin::BaXian),
                    Some("qi_qiang_yi") => Some(FlowerWin::QiQiangYi),
                    Some(_) => return Err(bad("unknown flower win")),
                },
                robbed_kong: need(&won, "robbed_kong")?,
                supplement: need(&won, "supplement")?,
            }),
            None => None,
        };
        Ok(PyHand(Hand {
            rules: rules(rules_from)?,
            wall: tiles(need(state, "wall")?)?,
            order: seating(need(state, "seating_order")?)?,
            dealer: seat(need(state, "dealer_pid")?)?,
            players: players.try_into().map_err(|_| bad("four players"))?,
            turn: seat(need(state, "turn")?)?,
            phase,
            done: need(state, "done")?,
            discards: need(state, "discard_count")?,
            kongs: need(state, "n_gang")?,
            last,
            robbing,
            answers: answers.try_into().map_err(|_| bad("four responses"))?,
            supplement: need(state, "supplement")?,
            open_kong: need(state, "open_kong_win")?,
            won,
        }))
    }

    fn __deepcopy__(&self, _memo: &Bound<PyAny>) -> Self {
        self.clone()
    }

    /// Everything about the hand, hidden tiles included, as JSON-compatible values.
    fn state<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let hand = &self.0;
        let state = PyDict::new(py);
        state.set_item("wall", list(&hand.wall))?;
        state.set_item("seating_order", hand.order.to_vec())?;
        state.set_item("dealer_pid", hand.dealer)?;
        state.set_item("turn", hand.turn)?;
        state.set_item("phase", phase_name(hand.phase))?;
        state.set_item("done", hand.done)?;
        state.set_item("discard_count", hand.discards)?;
        state.set_item("n_gang", hand.kongs)?;
        state.set_item("last_discard", show_last(py, hand.last, hand.robbing)?)?;
        state.set_item("robbing_kong", hand.robbing)?;
        let answers = PyList::empty(py);
        for answer in &hand.answers {
            let shown = answer.as_ref().map(|a| show_action(py, a, false));
            answers.append(shown.transpose()?)?;
        }
        state.set_item("responses", answers)?;
        state.set_item("supplement", hand.supplement)?;
        state.set_item("open_kong_win", hand.open_kong)?;
        let win = match hand.won {
            Some(won) => {
                let shown = PyDict::new(py);
                shown.set_item("winner", won.pid)?;
                shown.set_item("payer", won.payer)?;
                shown.set_item("tile", won.tile)?;
                let flower = won.flower.map(|f| match f {
                    FlowerWin::BaXian => "ba_xian",
                    FlowerWin::QiQiangYi => "qi_qiang_yi",
                });
                shown.set_item("flower", flower)?;
                shown.set_item("robbed_kong", won.robbed_kong)?;
                shown.set_item("supplement", won.supplement)?;
                Some(shown)
            }
            None => None,
        };
        state.set_item("win", win)?;
        let players = PyList::empty(py);
        for player in &hand.players {
            players.append(show_player(py, player)?)?;
        }
        state.set_item("players", players)?;
        Ok(state)
    }

    /// What one seat may do now. Empty when it is not asked, or has already answered.
    fn legal_actions<'py>(&self, py: Python<'py>, pid: usize) -> PyResult<Bound<'py, PyList>> {
        self.show_actions(py, &self.0.legal(seat(pid)?))
    }

    /// Every answer a seat has in this window, whether or not it already gave one.
    fn reactions<'py>(&self, py: Python<'py>, pid: usize) -> PyResult<Bound<'py, PyList>> {
        self.show_actions(py, &self.0.reactions(seat(pid)?))
    }

    /// Seats that have not answered yet, nearest to the discard first.
    fn pending(&self) -> Vec<usize> {
        self.0.pending()
    }

    /// Tiles the wall must keep, one more for each kong under `gang_plus_one`.
    fn reserved(&self) -> usize {
        self.0.reserved()
    }

    /// Apply one seat's choice and return the claim that took a discard, if any.
    ///
    /// Raises ValueError, changing nothing, when the choice is not legal.
    fn step<'py>(
        &mut self,
        py: Python<'py>,
        pid: usize,
        action: &Bound<'py, PyDict>,
    ) -> PyResult<Option<Bound<'py, PyDict>>> {
        let claim = self
            .0
            .step(seat(pid)?, &read_action(action)?)
            .map_err(bad)?;
        let Some(Claim {
            pid,
            action,
            tile,
            from,
        }) = claim
        else {
            return Ok(None);
        };
        let shown = show_action(py, &action, false)?;
        shown.set_item("pid", pid)?;
        shown.set_item("tile", tile)?;
        shown.set_item("from_pid", from)?;
        Ok(Some(shown))
    }

    /// What one seat may see: its own tiles and what is on the table.
    ///
    /// Other seats' concealed kongs stay hidden, also in `live_public`, until the hand is over.
    /// `blocks_win` lists the legal action types that let a win go and block later ones.
    fn observe<'py>(&self, py: Python<'py>, pid: usize) -> PyResult<Bound<'py, PyDict>> {
        let hand = &self.0;
        let me = &hand.players[seat(pid)?];
        let legal = hand.legal(pid);
        let mut blocks: Vec<&str> = Vec::new();
        for action in &legal {
            let name = kind_name(action);
            if !blocks.contains(&name) && hand.gives_up_win(pid, action, &legal) {
                blocks.push(name);
            }
        }
        let seen = PyDict::new(py);
        seen.set_item("player", pid)?;
        seen.set_item("phase", phase_name(hand.phase))?;
        seen.set_item("hand", list(&me.hand))?;
        seen.set_item("drawn", me.drawn)?;
        seen.set_item("flowers", list(&me.flowers))?;
        seen.set_item("melds", show_melds(py, &me.melds, false)?)?;
        seen.set_item("declared_ting", me.ready.is_some())?;
        seen.set_item("blocked_discards", list(&me.locked))?;
        seen.set_item("win_blocked", me.win_blocked)?;
        seen.set_item("blocks_win", blocks)?;
        let melds = PyList::empty(py);
        let rivers = PyList::empty(py);
        let from_drawn = PyList::empty(py);
        for (other, player) in hand.players.iter().enumerate() {
            let hide = other != pid && !hand.done;
            melds.append(show_melds(py, &player.melds, hide)?)?;
            let (river, drawn): (Vec<u8>, Vec<bool>) = player.river.iter().copied().unzip();
            rivers.append(list(&river))?;
            from_drawn.append(drawn)?;
        }
        seen.set_item("melds_all", melds)?;
        seen.set_item("rivers", rivers)?;
        seen.set_item("rivers_from_drawn", from_drawn)?;
        seen.set_item("live_public", list(&hand.live(pid)))?;
        seen.set_item("n_remaining", hand.wall.len())?;
        seen.set_item("last_discard", show_last(py, hand.last, hand.robbing)?)?;
        seen.set_item("legal_actions", self.show_actions(py, &legal)?)?;
        Ok(seen)
    }
}

impl PyHand {
    fn show_actions<'py>(
        &self,
        py: Python<'py>,
        actions: &[Action],
    ) -> PyResult<Bound<'py, PyList>> {
        let shown = PyList::empty(py);
        for action in actions {
            shown.append(show_action(py, action, self.0.phase == Phase::Turn)?)?;
        }
        Ok(shown)
    }
}

fn concealed(melds: &[Bound<PyDict>]) -> PyResult<Vec<Meld>> {
    melds
        .iter()
        .map(|meld| {
            Ok(Meld {
                kind: meld_kind(&need::<String>(meld, "type")?)?,
                tiles: need(meld, "tiles")?,
                from: None,
            })
        })
        .collect()
}

/// Do these concealed tiles and melds make five sets and a pair?
#[pyfunction]
pub fn is_win(tiles: Vec<u8>, melds: Vec<Bound<PyDict>>) -> bool {
    melds.len() <= 5
        && crate::hand::count(tiles.into_iter())
            .is_some_and(|c| crate::shape::is_win(&c, 5 - melds.len()))
}

/// Tiles that complete the hand, leaving out kinds whose four copies the player holds or shows.
#[pyfunction]
pub fn waits(tiles: Vec<u8>, melds: Vec<Bound<PyDict>>) -> PyResult<Vec<u32>> {
    Ok(list(&open_waits(&tiles, &concealed(&melds)?)))
}
