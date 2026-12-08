"""Wrong-typed JSON tiles (8.0, true) must be rejected without wedging the table."""
import pytest

from app.web import WebTable
from app.web_rooms import WebRoom


@pytest.fixture
def room(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr('app.web_rooms.time.monotonic', lambda: clock[0])
    room = WebRoom('1234ABCD', 'a', WebTable(42, human_pids={0, 1, 2, 3}))
    with room.changed:
        for sid in ('b', 'c', 'd'):
            room.join(sid)
        room.start('a')
        clock[0] += 1
        room.tick(clock[0])
    return room


def _discard(env, pid):
    return next(a for a in env.legal_actions(pid) if a['type'] == 'DISCARD')


def test_room_rejects_float_tile_then_accepts_integer(room):
    env = room.table.env
    actor = room.table.actor()
    sid = room.seats[actor]
    action = _discard(env, actor)
    bad = dict(action, tile=float(action['tile']))
    hand = list(env.players[actor].hand)
    with room.changed:
        before = room.snapshot(sid)
        with pytest.raises(ValueError):
            room.act(sid, room.version, 'float', bad)
        assert room.snapshot(sid) == before
        assert env.players[actor].hand == hand
        version = room.version
        room.act(sid, version, 'ok', action)
        assert room.version > version


def test_table_rejects_float_tile_then_accepts_integer():
    table = WebTable(42)
    while table.env.phase != 'TURN' or table.actor() != 0:
        table.act(table.bot.choose(table.env._obs(0)))
    action = _discard(table.env, 0)
    hand, drawn = list(table.env.players[0].hand), table.env.players[0].drawn
    with pytest.raises(ValueError):
        table.act(dict(action, tile=float(action['tile'])))
    assert (table.env.players[0].hand, table.env.players[0].drawn) == (hand, drawn)
    result = table.act(action)
    assert all(type(t) is int for river in result['rivers'] for t in river)


@pytest.mark.parametrize('action, expected', [
    ({'type': 'DISCARD', 'tile': 8}, True),
    ({'tile': 8, 'type': 'DISCARD'}, True),
    ({'type': 'DISCARD', 'tile': 8.0}, False),
    ({'type': 'DISCARD', 'tile': True}, False),
    ({'type': 'DISCARD', 'tile': 8, 'x': 1}, False),
    ({'type': 'DISCARD'}, False),
    (None, False),
    ([], False),
])
def test_legal_match(action, expected):
    from app.web_rooms import legal_match
    legal = [{'type': 'DISCARD', 'tile': 8}]
    assert (legal_match(action, legal) is legal[0]) is expected


def test_legal_match_rejects_bool_for_int():
    from app.web_rooms import legal_match
    assert legal_match({'type': 'X', 'tile': True}, [{'type': 'X', 'tile': 1}]) is None
