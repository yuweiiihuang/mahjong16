//! One table played without a server: the rules engine and both computer opponents.
//!
//! The exports use plain numbers and memory, so any WebAssembly host can call them: a browser
//! page, a worker or Node. The host supplies the shuffled wall and all timing.

pub mod greedy;
pub mod json;
pub mod neural;
pub mod session;
pub mod table;
pub mod view;

use std::cell::RefCell;

use json::Json;
use neural::Model;
use session::{Draw, Session, Start, Step};
use table::{code, Settings};

#[derive(Default)]
struct State {
    model: Option<Model>,
    session: Session,
    text: String,
    input: Vec<u8>,
}

thread_local!(static STATE: RefCell<State> = RefCell::default());

fn with<T>(run: impl FnOnce(&mut State) -> T) -> T {
    STATE.with(|s| run(&mut s.borrow_mut()))
}

/// Make room for `length` bytes of input and return where to write them.
#[no_mangle]
pub extern "C" fn input(length: usize) -> *mut u8 {
    with(|s| {
        s.input = vec![0; length];
        s.input.as_mut_ptr()
    })
}

/// Read the model from the input. Returns 1 when it can be used.
#[no_mangle]
pub extern "C" fn load_model() -> u32 {
    with(|s| {
        s.model = Model::load(&std::mem::take(&mut s.input));
        s.model.is_some() as u32
    })
}

// These play a whole table for one player; see `session`. Choices use the `table::code` numbers,
// and `text` gives what the last call wrote.

impl State {
    /// Take the input as i32 numbers.
    fn numbers(&mut self) -> Vec<i32> {
        let input = std::mem::take(&mut self.input);
        let number = |b: &[u8]| i32::from_le_bytes(b.try_into().unwrap());
        input.chunks_exact(4).map(number).collect()
    }

    fn write(&mut self, json: Json) {
        self.text = json.to_string();
    }

    fn played(&mut self, accepted: bool, frames: Vec<Json>) -> u32 {
        if accepted {
            self.write(
                self.session
                    .view()
                    .with(object! {playback: Json::List(frames)}),
            );
        }
        accepted as u32
    }
}

/// Open a new table with the default rules. It waits for `table_next` with everyone's points reset.
#[no_mangle]
pub extern "C" fn table_new() {
    with(|s| s.session = Session::default())
}

/// Set the rules from the input, as `Settings::read` takes them in i32. Returns 0 when they are
/// wrong or the first hand is already dealt.
#[no_mangle]
pub extern "C" fn table_rules() -> u32 {
    with(|s| {
        let settings = Settings::read(&s.numbers()).filter(|_| s.session.waiting());
        settings.map(|new| s.session.settings = new).is_some() as u32
    })
}

/// Deal the next hand from the input, four seats, three dice and the wall as i32. Returns 1 and
/// writes the table with its playback, or 0 when the input is wrong or a hand is in play.
#[no_mangle]
pub extern "C" fn table_next() -> u32 {
    with(|s| {
        let Some(draw) = Draw::read(&s.numbers(), &s.session.settings) else {
            return 0;
        };
        let mut frames = Vec::new();
        let dealt = s.session.next(draw, s.model.as_ref(), Some(&mut frames));
        s.played(dealt, frames)
    })
}

/// Take the player's choice. Returns 1 and writes the table with its playback, or 0 when the
/// choice is not allowed now.
#[no_mangle]
pub extern "C" fn table_act(choice: u32) -> u32 {
    with(|s| {
        let mut frames = Vec::new();
        let taken = s.session.act(choice, s.model.as_ref(), Some(&mut frames));
        s.played(taken, frames)
    })
}

/// Set the opponents' levels, bit n for an advanced seat n. A hand in play keeps its own.
#[no_mangle]
pub extern "C" fn table_levels(advanced: u32) {
    with(|s| {
        s.session
            .set_advanced(std::array::from_fn(|pid| advanced >> pid & 1 == 1))
    })
}

/// Set whether a ready player's drawn tile is discarded without asking, then play on when that
/// was all the player had left to do. Writes the table with its playback.
#[no_mangle]
pub extern "C" fn table_auto_discard(on: u32) {
    with(|s| {
        let mut frames = Vec::new();
        s.session
            .set_auto_discard(on != 0, s.model.as_ref(), Some(&mut frames));
        s.played(true, frames);
    })
}

/// Write the deal and every action, or null before the first hand. `solo/tools/open_report.py`
/// turns them into a full record for `app.replay`.
#[no_mangle]
pub extern "C" fn table_record() {
    with(|s| s.write(s.session.record()))
}

/// Keep seats, bit n for seat n, on the standard level for this hand, after `table_restore`.
#[no_mangle]
pub extern "C" fn table_degraded(seats: u32) {
    with(|s| s.session.degraded = std::array::from_fn(|pid| seats >> pid & 1 == 1))
}

/// Write the table.
#[no_mangle]
pub extern "C" fn table_view() {
    with(|s| s.write(s.session.view()))
}

/// Write what rebuilds this hand: the numbers it began with, every choice since as
/// `[seat, code]`. Also the count of moves the player's next choice belongs to, whether the hand
/// is over, and which advanced seats fell back to the standard level.
#[no_mangle]
pub extern "C" fn table_save() {
    with(|s| {
        let session = &s.session;
        let step = |s: &Step| Json::from([s.pid as u32, code(&s.action)]);
        let start = session.start.as_ref().map(Start::write);
        let steps = Json::List(session.steps.iter().map(step).collect());
        s.write(object! {
            start: start,
            steps: steps,
            moves: session.moves,
            done: session.table.hand.done,
            degraded: session.degraded,
        });
    })
}

/// Rebuild a saved hand from the input: `start`, then seat and code for each step, as i32.
/// The rules and the automatic discard setting stay. Returns 0, keeping the present table, when
/// the hand cannot have been played like that.
#[no_mangle]
pub extern "C" fn table_restore() -> u32 {
    with(|s| {
        let numbers = s.numbers();
        let Some((start, steps)) = numbers.split_at_checked(Start::length(&s.session.settings))
        else {
            return 0;
        };
        if steps.len() % 2 != 0 {
            return 0;
        }
        let steps: Vec<_> = steps
            .chunks_exact(2)
            .map(|p| (p[0] as usize, p[1] as u32))
            .collect();
        let settings = s.session.settings.clone();
        let session = Start::read(start, &settings).and_then(|start| {
            Session::restore(
                settings,
                start,
                &steps,
                s.model.as_ref(),
                s.session.auto_discard,
            )
        });
        session.map(|session| s.session = session).is_some() as u32
    })
}

#[no_mangle]
pub extern "C" fn text() -> *const u8 {
    with(|s| s.text.as_ptr())
}

#[no_mangle]
pub extern "C" fn text_length() -> usize {
    with(|s| s.text.len())
}
