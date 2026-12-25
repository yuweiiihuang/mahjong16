"""Built-in advanced opponent: one small transformer evaluated with NumPy, without search.

The network scores every legal action from what the seat can see. Two inputs are computed from the
hand left after each action: how many tiles it still needs to win, and which unseen tiles help.
Weights and lookup tables live in one file that must match ``MODEL_SHA256``.
"""
from __future__ import annotations

import hashlib
from io import BytesIO
import json
import os
from pathlib import Path

# Matrices here are tiny; extra BLAS threads only take CPU time from other tables.
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
import numpy as np  # noqa: E402

MODEL_PATH = Path(__file__).parent / 'models' / 'neural-v1.npz'
MODEL_SHA256 = 'de4b8400ac758c4990e0eac51f5a84f018c6a664cc3a8fcedd77e3331afb0ef7'

_KINDS = ('DISCARD', 'TING', 'HU', 'PASS', 'CHI', 'PONG', 'GANG', 'ANGANG', 'KAKAN')
_TILES_FROM_HAND = np.array([1, 1, 0, 0, 0, 2, 3, 4, 1])  # copies of `tile`, by kind
_WINDS = ('E', 'S', 'W', 'N')
_SOURCES = ('TSUMO', 'RON', 'QIANG_GANG')
_MELDS = ('CHI', 'PONG', 'GANG', 'ANGANG', 'KAKAN')
_MELD_SIZES = np.array([3, 3, 4, 4, 4])
_HEADS = 4
_LAYERS = 3
_FAR = 99  # table value for an unreachable hand shape
_PLACES = 5 ** np.arange(8, -1, -1)  # base-5 code of the counts in one suit


def _one_hot(value: object, values: tuple) -> list[float]:
    return [float(value == item) for item in values]


def _tile_counts(tiles: list, count: int = 34) -> list[float]:
    result = [0.0] * count
    for tile in tiles:
        if tile is not None:
            if type(tile) is not int or not 0 <= tile < count:
                raise ValueError('Invalid visible tile')
            result[tile] += 0.25
    return result


def encode(obs: dict) -> tuple[np.ndarray, np.ndarray]:
    """Encode only visible fields; seats are relative to the player and actions keep their order."""
    winds, pid = obs['seat_winds'], obs['player']
    if len(winds) != 4 or set(winds) != set(_WINDS):
        raise ValueError('Invalid seat winds')
    origin = _WINDS.index(winds[pid])
    seats = [winds.index(_WINDS[(origin + offset) % 4]) for offset in range(4)]
    state = _tile_counts(obs['hand'])
    state += _tile_counts([obs['drawn']])
    state += _tile_counts(obs['blocked_discards'])
    state += [float(obs['phase'] == 'REACTION'), obs['n_remaining'] / 144]
    state += _one_hot(obs['quan_feng'], _WINDS)
    state += _one_hot(winds[pid], _WINDS)
    state += [obs['dealer_streak'] / 10]
    for seat in seats:
        player = obs['players'][seat]
        state += _tile_counts(obs['rivers'][seat])
        state += _tile_counts(player['flowers'], 42)[34:]
        state += [player['count'] / 17, float(player['has_drawn']),
                  float(player['declared_ting']), float(seat == obs['dealer'])]
        for kind in _MELDS:
            tiles = [t for meld in player['melds'] if meld['type'] == kind for t in meld['tiles']]
            state += _tile_counts(tiles) + [tiles.count(None) / 4]
    last = obs['last_discard']
    state += _tile_counts([] if last is None else [last['tile']])
    state += _one_hot(None if last is None else seats.index(last['pid']), (0, 1, 2, 3))
    actions = []
    for action in obs['legal_actions']:
        if action['type'] not in _KINDS:
            raise ValueError('Unknown action type')
        actions.append(_one_hot(action['type'], _KINDS) + _tile_counts([action.get('tile')])
                       + _tile_counts(action.get('use', []))
                       + _one_hot(action.get('from'), ('hand', 'drawn'))
                       + _one_hot(action.get('source'), _SOURCES))
    return np.array(state, np.float32), np.array(actions, np.float32)


def _merge(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Combine tiles needed by two disjoint groups, for each count of melds with or without eyes."""
    a, b = np.broadcast_arrays(a, b)
    out = np.full(a.shape, _FAR, np.uint8)
    for melds in range(6):
        for left in range(melds + 1):
            x, y = a[..., left, :], b[..., melds - left, :]
            plain, eyes = out[..., melds, 0], out[..., melds, 1]
            np.minimum(plain, x[..., 0] + y[..., 0], out=plain)
            np.minimum(eyes, np.minimum(x[..., 1] + y[..., 0], x[..., 0] + y[..., 1]), out=eyes)
    return out


def _complete(a: np.ndarray, b: np.ndarray, need: np.ndarray) -> np.ndarray:
    """Tiles still needed for exactly ``need`` melds and one pair across two groups."""
    other = need[..., None] - np.arange(6)
    index = np.broadcast_to(np.maximum(other, 0)[..., None], (*other.shape, 2))
    y = np.take_along_axis(b, index, -2)
    best = np.minimum(a[..., 1] + y[..., 0], a[..., 0] + y[..., 1])
    return np.minimum(np.where(other >= 0, best, _FAR).min(-1), _FAR)


def missing_tiles(tables: tuple[np.ndarray, np.ndarray], hand: np.ndarray,
                  melds: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return tiles needed to win from each hand, now and after adding one of each tile."""
    suit, honor = tables
    need = np.clip(5 - melds, 0, 5)
    codes = [(hand[..., 9 * s:9 * s + 9] * _PLACES).sum(-1) for s in range(3)]
    codes.append((hand[..., 27:] * _PLACES[2:]).sum(-1))
    parts = [(suit if s < 3 else honor)[code] for s, code in enumerate(codes)]
    halves = _merge(parts[0], parts[1]), _merge(parts[2], parts[3])
    now = _complete(*halves, need)
    after = []
    for s in range(4):
        size, table, places = (9, suit, _PLACES) if s < 3 else (7, honor, _PLACES[2:])
        code = codes[s][..., None] + places * (hand[..., 9 * s:9 * s + size] < 4)
        grown = _merge(table[code], parts[s ^ 1][..., None, :, :])
        rest = np.broadcast_to(halves[1 - s // 2][..., None, :, :], grown.shape)
        after.append(_complete(grown, rest, np.broadcast_to(need[..., None], code.shape)))
    return now, np.concatenate(after, -1)


def _counts(values: np.ndarray) -> np.ndarray:
    return np.rint(values).astype(np.int64)


def _progress(tables: tuple[np.ndarray, np.ndarray], state: np.ndarray,
              actions: np.ndarray) -> np.ndarray:
    """Describe the hand left by each action: tiles missing, and unseen tiles that reduce it.

    PONG and GANG actions carry no tile, so their copies stay in the hand counted here. The weights
    expect exactly these inputs; counting differently needs a new model file and version.
    """
    hand = _counts((state[:34] + state[34:68]) * 4)
    seats = state[113:997].reshape(4, 221)
    own = seats[0, 46:].reshape(5, 35)[:, :34].sum(-1) * 4
    fixed = _counts(own / _MELD_SIZES).sum()
    seen = seats[:, :34].sum(0) + seats[:, 46:].reshape(20, 35)[:, :34].sum(0)
    unseen = np.clip(4 - hand - _counts(seen * 4), 0, 4)
    kind, tile, use = actions[:, :9], _counts(actions[:, 9:43] * 4), _counts(actions[:, 43:77] * 4)
    used = tile * _counts(kind @ _TILES_FROM_HAND)[:, None] + use * (kind[:, 4:5] > .5)
    now, after = missing_tiles(tables, np.clip(hand - used, 0, 4),
                               fixed + _counts(kind[:, 4:8].sum(-1)))
    useful = (after < now[:, None]) * unseen
    return np.concatenate([np.eye(9)[np.minimum(now, 8)], useful.sum(-1, keepdims=True) / 20,
                           useful / 4], -1).astype(np.float32)


class NeuralStrategy:
    """Choose deterministically from a player-visible observation; safe to share across tables."""

    def __init__(self, path: Path = MODEL_PATH, sha256: str = MODEL_SHA256) -> None:
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != sha256:
            raise ValueError(f'Model file does not match its expected SHA-256: {path.name}')
        with np.load(BytesIO(content), allow_pickle=False) as data:
            weights = {name: data[name] for name in data.files}
        self._tables = weights.pop('table_suit'), weights.pop('table_honor')
        self._weights = weights
        suits = [tile // 9 for tile in range(34)]
        ranks = [tile % 9 + 1 if tile < 27 else 0 for tile in range(34)]
        self._tile_bias = (weights['tile_id.weight'] + weights['suit.weight'][suits]
                           + weights['rank.weight'][ranks])

    def choose(self, obs: dict, rules: object = None) -> dict:
        """Return the best-scored legal action; ``rules`` is accepted but not used."""
        actions = list({json.dumps(a, sort_keys=True): a for a in obs['legal_actions']}.values())
        if len(actions) == 1:
            return actions[0]
        return actions[int(self.scores({**obs, 'legal_actions': actions}).argmax())]

    def scores(self, obs: dict) -> np.ndarray:
        """Score every legal action in order; only the ranking is meaningful."""
        state, actions = encode(obs)
        memory = self._board(state)
        query = self._linear('action',
                             np.concatenate([actions, _progress(self._tables, state, actions)], -1))
        x = query + self._attend('attention', self._norm('query_norm', query), memory)
        x = x + self._feed('action_ff.1', 'action_ff.3', self._norm('action_ff.0', x))
        return self._linear('policy', x)[:, 0]

    def _board(self, state: np.ndarray) -> np.ndarray:
        """Turn the state into one table token, 34 tile tokens and four seat tokens."""
        players = state[113:997].reshape(4, 221)
        melds = players[:, 46:].reshape(4, 5, 35)
        tiles = np.concatenate([state[:102].reshape(3, 34).T, players[:, :34].T,
                                melds[:, :, :34].reshape(20, 34).T, state[997:1031, None]], -1)
        seats = np.concatenate([players[:, 34:46], melds[:, :, 34]], -1)
        table = np.concatenate([state[102:113], state[1031:]])
        x = np.concatenate([self._linear('global_state', table)[None],
                            self._linear('tiles', tiles) + self._tile_bias,
                            self._linear('seats', seats) + self._weights['seat_id.weight']])
        for layer in range(_LAYERS):
            name = f'state.layers.{layer}.'
            normed = self._norm(name + 'norm1', x)
            x = x + self._attend(name + 'self_attn', normed, normed)
            x = x + self._feed(name + 'linear1', name + 'linear2', self._norm(name + 'norm2', x))
        return self._norm('state.norm', x)

    def _linear(self, name: str, x: np.ndarray) -> np.ndarray:
        return x @ self._weights[name + '.weight'].T + self._weights[name + '.bias']

    def _feed(self, first: str, second: str, x: np.ndarray) -> np.ndarray:
        return self._linear(second, np.maximum(self._linear(first, x), 0))

    def _norm(self, name: str, x: np.ndarray) -> np.ndarray:
        centered = x - x.mean(-1, keepdims=True)
        scale = np.sqrt((centered * centered).mean(-1, keepdims=True) + 1e-5)
        return centered / scale * self._weights[name + '.weight'] + self._weights[name + '.bias']

    def _attend(self, name: str, query: np.ndarray, memory: np.ndarray) -> np.ndarray:
        weight = self._weights[name + '.in_proj_weight']
        bias = self._weights[name + '.in_proj_bias']
        width = query.shape[-1]

        def project(x: np.ndarray, part: int) -> np.ndarray:
            block = slice(part * width, (part + 1) * width)
            return (x @ weight[block].T + bias[block]).reshape(
                len(x), _HEADS, width // _HEADS).transpose(1, 0, 2)

        q, k, v = project(query, 0), project(memory, 1), project(memory, 2)
        share = q @ k.transpose(0, 2, 1) / np.float32((width // _HEADS) ** .5)
        share = np.exp(share - share.max(-1, keepdims=True))
        share /= share.sum(-1, keepdims=True)
        joined = (share @ v).transpose(1, 0, 2).reshape(len(query), width)
        return self._linear(name + '.out_proj', joined)
