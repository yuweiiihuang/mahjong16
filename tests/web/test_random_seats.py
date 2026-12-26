"""New tables draw seats and the first opener; East deals first and every viewer stays at zero."""
import pytest

from app.hand_store import HandStore, stored_hand
from app.web import WebTable
from app.web_rooms import RoomRegistry
from tests.web.test_record_api import call, server

WINDS = ['E', 'S', 'W', 'N']
SEEDS = range(40)


def seats(state):
    return {key: state[key] for key in ('seat_winds', 'seating_order', 'dealer', 'opener', 'dice')}


def assert_first_hand(state):
    assert [state['seat_winds'][pid] for pid in state['seating_order']] == WINDS
    assert state['seat_winds'][state['dealer']] == 'E'
    order, dealer = state['seating_order'], state['dealer']
    assert state['opener'] == order[(order.index(dealer) + sum(state['dice']) - 1) % 4]
    assert (state['quan_feng'], state['dealer_streak'], state['totals']) == ('E', 0, [1000] * 4)


def test_new_tables_draw_seats_and_the_first_opener():
    first_hands = []
    for seed in SEEDS:
        state = WebTable(seed).snapshot()
        assert_first_hand(state)
        first_hands.append(state)
    assert {state['dealer'] for state in first_hands} == {0, 1, 2, 3}
    assert {state['seating_order'].index(state['opener'])
            for state in first_hands} == {0, 1, 2, 3}
    assert len({tuple(state['seating_order']) for state in first_hands}) > 8


def test_opening_another_table_draws_again():
    table = WebTable(7)
    orders = set()
    for seed in SEEDS:
        table.env.reset_rng_seed = seed
        table.new_table()
        assert_first_hand(table.snapshot())
        orders.add(tuple(table.env.seating_order))
    assert len(orders) > 8


def assert_seats_hidden(state):
    assert seats(state) == {'seat_winds': [None] * 4, 'seating_order': [0, 1, 2, 3],
                            'dealer': None, 'opener': None, 'dice': None}


def test_practice_draws_seats_on_start_and_plays_back_bots(tmp_path):
    with server(tmp_path / 'hands.sqlite3', waiting=True) as (address, _, _):
        _, waiting, cookie = call(address, '/api/state')
        cookie = cookie.split(';')[0]
        assert_seats_hidden(waiting)
        status, state, _ = call(address, '/api/start', cookie, {})
        assert status == 200
        assert_first_hand(state)
        assert state['dealer'] != 0, 'This seed must seat a bot dealer'
        discards = [frame for frame in state['playback'] if frame['type'] == 'DISCARD']
        assert discards[0]['pid'] == state['dealer']
        assert state['legal_actions']
        _, reloaded, _ = call(address, '/api/state', cookie)
        assert seats(reloaded) == seats(state)


def test_a_new_practice_table_hides_the_previous_seats():
    table = WebTable(7)
    table.new_table(waiting=True)
    assert_seats_hidden(table.snapshot())


@pytest.mark.parametrize('seed', [1, 2, 3, 4, 5, 6])
def test_room_draws_on_start_and_keeps_seats_through_takeover_and_resume(
        tmp_path, monkeypatch, seed):
    clock = [100.0]
    monkeypatch.setattr('app.web_rooms.time.monotonic', lambda: clock[0])
    store = HandStore(tmp_path / 'hands.sqlite3')
    try:
        registry = RoomRegistry()
        room = registry.create('host', lambda **kwargs: WebTable(
            seed, record_store=store, defer_recording=True, **kwargs),
            player_id='host', name='房主')
        registry.join('gone', room.code, name='離開', player_id='gone')
        registry.join('friend', room.code, name='朋友', player_id='friend')
        for sid in ('host', 'gone', 'friend'):
            assert_seats_hidden(room.snapshot(sid))
        registry.leave('gone')
        assert_seats_hidden(room.snapshot('host'))
        assert [member['human'] for member in room.snapshot('host')['room']['members']] == [
            True, False, True, False]
        with room.changed:
            room.start('host')

        # Each viewer is index zero, with names and winds rotated together.
        by_wind = []
        for sid, name in (('host', '房主'), ('friend', '朋友')):
            state = room.snapshot(sid)
            assert_first_hand(state)
            members = [member['name'] for member in state['room']['members']]
            assert members[0] == name
            by_wind.append(dict(zip(state['seat_winds'], members)))
        assert by_wind[0] == by_wind[1]

        # A latecomer takes over a bot seat and its existing wind.
        winds = list(room.table.env.seat_winds)
        registry.join('late', room.code, name='晚到', player_id='late')
        late = room.snapshot('late')
        assert late['seat_winds'][0] == winds[1]
        assert late['hand'] == room.table.env.players[1].hand
        assert late['room']['members'][0]['name'] == '晚到'

        document = stored_hand(tmp_path / 'hands.sqlite3',
                               room.table.env.recorder.records[-1]['hand_id'])
        restored = WebTable.restore(document, store)
        for pid in range(4):
            assert seats(restored.snapshot(pid)) == seats(room.table.snapshot(pid))
        assert [player['name'] for player in restored.record_players[:3]] == ['房主', '晚到', '朋友']
    finally:
        store.close()
