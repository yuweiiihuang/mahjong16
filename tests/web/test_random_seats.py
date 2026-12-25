"""New tables draw seats and the first opener; East deals first and every viewer stays at zero."""
import pytest

from app.hand_store import HandStore, stored_hand
from app.web import WebTable
from app.web_rooms import RoomRegistry, WebRoom
from tests.web.test_record_api import call, server

WINDS = ['E', 'S', 'W', 'N']
SEEDS = range(40)


def seats(state):
    return {key: state[key] for key in ('seat_winds', 'seating_order', 'dealer', 'opener')}


def assert_first_hand(state):
    assert [state['seat_winds'][pid] for pid in state['seating_order']] == WINDS
    assert state['seat_winds'][state['dealer']] == 'E'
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


def test_practice_start_keeps_shown_seats_and_plays_back_bots(tmp_path):
    with server(tmp_path / 'hands.sqlite3', waiting=True) as (address, handler, _):
        _, waiting, cookie = call(address, '/api/state')
        cookie = cookie.split(';')[0]
        status, state, _ = call(address, '/api/start', cookie, {})
        assert status == 200 and seats(state) == seats(waiting)
        assert_first_hand(state)
        assert state['dealer'] != 0, 'This seed must seat a bot dealer'
        discards = [frame for frame in state['playback'] if frame['type'] == 'DISCARD']
        assert discards[0]['pid'] == state['dealer']
        assert state['legal_actions']


@pytest.mark.parametrize('seed', [1, 2, 3, 4, 5, 6])
def test_lobby_seats_hold_through_join_deal_takeover_and_resume(tmp_path, monkeypatch, seed):
    clock = [100.0]
    monkeypatch.setattr('app.web_rooms.time.monotonic', lambda: clock[0])
    store = HandStore(tmp_path / 'hands.sqlite3')
    try:
        registry = RoomRegistry()
        room = registry.create('host', lambda **kwargs: WebTable(
            seed, record_store=store, defer_recording=True, **kwargs),
            player_id='host', name='房主')
        lobby = seats(room.snapshot('host'))
        registry.join('friend', room.code, name='朋友', player_id='friend')
        assert seats(room.snapshot('host')) == lobby
        friend_lobby = seats(room.snapshot('friend'))
        with room.changed:
            room.start('host')
        assert seats(room.snapshot('host')) == lobby
        assert seats(room.snapshot('friend')) == friend_lobby
        assert_first_hand(room.snapshot('friend'))

        # Each viewer is index zero, with names and winds rotated together.
        by_wind = [{wind: member['name'] for wind, member in zip(
            state['seat_winds'], state['room']['members'])}
            for state in (room.snapshot('host'), room.snapshot('friend'))]
        assert by_wind[0] == by_wind[1]
        assert room.snapshot('friend')['room']['members'][0]['name'] == '朋友'

        # A latecomer takes over a bot seat and its existing wind.
        winds = list(room.table.env.seat_winds)
        registry.join('late', room.code, name='晚到', player_id='late')
        late = room.snapshot('late')
        assert late['seat_winds'][0] == winds[2]
        assert late['hand'] == room.table.env.players[2].hand
        assert late['room']['members'][0]['name'] == '晚到'

        document = stored_hand(tmp_path / 'hands.sqlite3', room.table.env.recorder.records[-1]['hand_id'])
        restored = WebTable.restore(document, store)
        for pid in range(4):
            assert seats(restored.snapshot(pid)) == seats(room.table.snapshot(pid))
        assert [player['name'] for player in restored.record_players[:3]] == ['房主', '朋友', '晚到']
    finally:
        store.close()
