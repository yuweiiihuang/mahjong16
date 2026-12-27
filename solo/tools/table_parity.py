"""Play whole tables on the Python server's table and on the Rust one, and compare every answer.

Both get the same rules, seats, dice, walls and choices. After each call the page's state, playback and
settlement must be equal, field by field, and the hand must survive being saved and rebuilt.

Run from the repository root after `cargo build --release` in solo/:
python solo/tools/table_parity.py FIRST_SEED TABLES HANDS

Seeds 1 to 4 play the default rules and three fixed sets; later seeds draw their own.
"""
from __future__ import annotations

from collections import Counter
import ctypes
from dataclasses import asdict
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT))

from app.episode import observation
from app.web import WebTable
from bots.neural import _KINDS, NeuralStrategy
from domain import Mahjong16Env, Ruleset
from domain.gameplay.recording import replay_hand
from build_info import record_header
from open_report import full_record

LEVELS = (['standard'] * 4, ['standard'] + ['advanced'] * 3,
          ['standard', 'advanced', 'standard', 'advanced'])
# In the order `Settings::read` in solo/src/table.rs takes them. Without its own flower tai, a table
# counts 正花 as 0.
DEFAULTS = {
    'base_points': 100, 'tai_points': 20, 'tai_cap': None, 'include_flowers': True,
    'own_flower_tai': True, 'enable_flower_wins': True,
    'pass_blocks_wins': True, 'pass_blocks_pong': True,
    'allow_upstream_gang': False, 'allow_immediate_kakan_after_pong': False,
    'allow_open_kong_draw_win': False, 'allow_same_tile_discard_after_chi': False,
    'allow_other_end_discard_after_chi': False, 'allow_same_tile_discard_after_pong': False,
}
FLAGS = [name for name, value in DEFAULTS.items() if isinstance(value, bool)]
CHANGES = (
    {},
    {'base_points': 50, 'tai_cap': 3, **{name: name.startswith('allow_') for name in FLAGS[3:]}},
    {'base_points': 300, 'tai_points': 100, 'include_flowers': False},
    {'own_flower_tai': False, 'enable_flower_wins': False, 'allow_open_kong_draw_win': True},
)
# Names and links the page's side fills in.
HOST = ('decision_token', 'player_name')


class RustTable:
    def __init__(self) -> None:
        self.lib = ctypes.CDLL(str(ROOT / 'solo/target/release/libmahjong16_solo.so'))
        self.lib.input.restype = self.lib.text.restype = ctypes.c_void_p
        self.lib.text_length.restype = ctypes.c_size_t
        self.lib.input.argtypes = [ctypes.c_size_t]

    def give(self, data: bytes) -> None:
        ctypes.memmove(self.lib.input(len(data)), data, len(data))

    def numbers(self, values: list[int]) -> None:
        self.give(b''.join(value.to_bytes(4, 'little', signed=True) for value in values))

    def text(self) -> dict:
        return json.loads(ctypes.string_at(self.lib.text(), self.lib.text_length()))

    def view(self) -> dict:
        self.lib.table_view()
        return self.text()

    def save(self) -> dict:
        self.lib.table_save()
        return self.text()


def rules_of(seed: int) -> dict:
    if seed <= len(CHANGES):
        return {**DEFAULTS, **CHANGES[seed - 1]}
    pick = random.Random(seed)
    return {**DEFAULTS, **{name: pick.random() < .5 for name in FLAGS},
            'base_points': pick.randrange(10001), 'tai_points': pick.randrange(10001),
            'tai_cap': pick.choice([None, 1, 5, 1000])}


def ruleset(rules: dict) -> Ruleset:
    settings = {name: value for name, value in rules.items() if name != 'own_flower_tai'}
    settings['enable_flower_wins'] &= settings['include_flowers']
    return Ruleset(randomize_seating_and_dealer=False, **settings,
                   award_tai={} if rules['own_flower_tai'] else {'zheng_hua': 0})


class Table(WebTable):
    """The server's table with chosen rules and the advanced opponent answering at once."""

    model = NeuralStrategy()

    def __init__(self, rules: Ruleset, seed: int) -> None:
        super().__init__(seed=seed, waiting=True)
        self.env = Mahjong16Env(rules, seed=seed)
        self.new_table(waiting=True)

    def choose_bot(self, pid: int) -> dict:
        if self.ai_levels[pid] == 'advanced':
            return self.model.choose(observation(self.env, pid))
        return super().choose_bot(pid)


_shuffled = Mahjong16Env._shuffled_wall


def _collect_flowers(wall: list[int], rng: random.Random) -> None:
    """Give one place in the deal seven or eight flowers, which shuffled walls hardly ever do."""
    first, second = rng.sample(range(4), 2)
    # Seats take turns taking four tiles from the end of the wall.
    spots = [-1 - (seats * 4 + tile) for seats in (first, first + 4) for tile in range(4)]
    if rng.random() < .7:
        spots[7] = rng.choice([-1 - second * 4, -70 - rng.randrange(20)])
    for flower, spot in zip(range(34, 42), spots):
        at = wall.index(flower)
        wall[at], wall[spot] = wall[spot], wall[at]


def _keep(self: Mahjong16Env) -> list[int]:
    self.dealt_wall = _shuffled(self)
    # The first shuffle is the placeholder nobody sees.
    if hasattr(self, 'hand') and self.rules.include_flowers and self.rng.random() < .15:
        _collect_flowers(self.dealt_wall, self.rng)
    return list(self.dealt_wall)


Mahjong16Env._shuffled_wall = _keep


def code(action: dict) -> int:
    a, b = action.get('tile', 0), int(action.get('from') == 'drawn')
    if action['type'] == 'CHI':
        a, b = action['use']
    return _KINDS.index(action['type']) | a << 4 | b << 10


def same(ours: object, theirs: object, path: str) -> None:
    """Fail with the first place where the two differ."""
    if isinstance(ours, dict) and isinstance(theirs, dict):
        names = (set(ours) | set(theirs)) - set(HOST)
        for name in sorted(names):
            if name not in ours or name not in theirs:
                raise AssertionError(f'{path}.{name} is missing on one side')
            same(ours[name], theirs[name], f'{path}.{name}')
    elif isinstance(ours, list) and isinstance(theirs, list) and len(ours) == len(theirs):
        for i, pair in enumerate(zip(ours, theirs)):
            same(*pair, f'{path}[{i}]')
    elif ours != theirs or type(ours) is not type(theirs):
        raise AssertionError(f'{path}: Python {ours!r}, Rust {theirs!r}')


RECORD = record_header()


def check_record(rust: RustTable, env: Mahjong16Env, rules: Ruleset) -> None:
    """The hand must replay from the browser's record to the same end, move for move."""
    rust.lib.table_record()
    record = full_record({**RECORD, 'rules': asdict(rules), 'hand_id': 'x', **rust.text()})
    assert replay_hand(record).hand.state() == env.hand.state()


def main() -> None:
    first, tables, hands = map(int, sys.argv[1:4])
    rust = RustTable()
    rust.give((ROOT / 'solo/out/model.bin').read_bytes())
    assert rust.lib.load_model() == 1
    seen: Counter = Counter()
    for seed in range(first, first + tables):
        pick = random.Random(seed)
        chosen = rules_of(seed)
        rules = ruleset(chosen)
        python = Table(rules, seed)
        python.public_moves = 0
        rust.lib.table_new()
        rust.numbers([int(value or 0) for value in chosen.values()])
        assert rust.lib.table_rules() == 1
        waiting = json.loads(json.dumps(python.snapshot()))
        # The Python placeholder is a real deal nobody may see, and this leftover count shows it.
        waiting['n_remaining'] = 0
        same(waiting, rust.view(), 'waiting')
        for number in range(hands):
            levels = LEVELS[(seed + number) % 3]
            python.set_ai_levels(list(levels))
            bits = sum((level == 'advanced') << pid for pid, level in enumerate(levels))
            rust.lib.table_levels(bits)
            python.auto_ting_discard[0] = auto = pick.random() < .8
            rust.lib.table_auto_discard(int(auto))
            frames: list = []
            python.start_hand(frames)
            env = python.env
            rust.numbers([*env.seating_order, *env.dice, *env.dealt_wall])
            assert rust.lib.table_next() == 1
            where = f'seed {seed} hand {number}'
            for turn in range(400):
                state = json.loads(json.dumps({**python.snapshot(), 'playback': frames}))
                same(state, rust.text(), f'{where} turn {turn}')
                saved = rust.save()
                assert saved['moves'] == python.public_moves - python.moves_before
                seen['states'] += 1 + len(frames)
                if pick.random() < .2 or env.done:
                    before = rust.view()
                    rust.numbers([*saved['start'], *(n for step in saved['steps'] for n in step)])
                    assert rust.lib.table_restore() == 1
                    same(before, rust.view(), f'{where} turn {turn} rebuilt')
                    if env.done:
                        check_record(rust, env, rules)
                        seen['records'] += 1
                    seen['rebuilt'] += 1
                if env.done:
                    break
                legal = env.legal_actions(0)
                action = (pick.choice(legal) if pick.random() < .15
                          else python.bot.choose(observation(env, 0)))
                action = next(a for a in legal if code(a) == code(action))
                assert rust.lib.table_act(0x7fff) == 0
                assert rust.lib.table_act(code(action)) == 1
                result = python.act(action)
                frames = result['playback']
            assert env.done, f'{where} did not end'
            rust.numbers([int(value or 0) for value in DEFAULTS.values()])
            assert rust.lib.table_rules() == 0, 'rules changed on an open table'
            seen['hands'] += 1
            seen['draws' if env.winner is None else env.win_source] += 1
            seen['player wins'] += env.winner == 0
            seen['flower wins'] += env.flower_win_type is not None
            seen['wind changes'] += python.manager.state.quan_feng != env.quan_feng
            seen['new seats'] += python.manager.state.jang_count != state['jang_count']
            seen['longest streak'] = max(seen['longest streak'], env.dealer_streak)
    print(dict(seen))


_start = Table.start_hand


def _counted(self: Table, playback: list | None = None) -> None:
    self.moves_before = self.public_moves
    _start(self, playback)


Table.start_hand = _counted

if __name__ == '__main__':
    main()
