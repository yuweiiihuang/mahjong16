"""Online-room privacy, concurrency, reconnect and actual HTTP contracts."""
import html
import http.client
import hmac
import json
import re
import threading
import time
from copy import deepcopy
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

import pytest

from app.web import WebHandler, WebTable, login_target
from app.web_rooms import RoomRegistry, WebRoom
from domain.tiles import is_flower
from tests.helpers.table import editable

pytestmark = pytest.mark.usefixtures('seats_in_order')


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
    return room, clock


def test_each_player_gets_only_own_hand_and_correct_relative_seats(room):
    room, _ = room
    env = editable(room.table.env)
    env.players[1].melds = [{'type': 'ANGANG', 'tiles': [8] * 4, 'from_pid': None}]
    room.table.events = [{'pid': 1, 'type': 'ANGANG', 'tile': 8},
                         {'pid': 1, 'type': 'TING', 'tile': 0, 'waits': [3, 4]}]
    for viewer, sid in enumerate(('a', 'b', 'c', 'd')):
        state = room.snapshot(sid)
        assert state['hand'] == env.players[viewer].hand
        assert state['drawn'] == env.players[viewer].drawn
        assert state['player'] == 0
        assert state['dealer'] == (env.dealer_pid - viewer) % 4
        assert state['actor'] == (room.table.actor() - viewer) % 4
        assert bool(state['legal_actions']) == (viewer == room.table.actor())
        assert 'live_public' not in state
        assert all('hand' not in player for player in state['players'])
        kong = state['players'][(1 - viewer) % 4]['melds'][0]
        assert kong['tiles'] == ([8] * 4 if viewer == 1 else [None] * 4)
        if viewer != 1:
            assert 'tile' not in state['events'][0]
            assert 'waits' not in state['events'][1]
    assert env.players[1].melds[0]['tiles'] == [8] * 4


def draw_tile(env):
    return env.wall.pop(max(i for i, tile in enumerate(env.wall) if not is_flower(tile)))


def test_stale_wrong_seat_and_duplicate_actions(room):
    room, _ = room
    action = room.table.env.legal_actions(0)[0]
    with room.changed:
        before = room.snapshot('a')
        with pytest.raises(ValueError):
            room.act('b', room.version, 'wrong-seat', action)
        with pytest.raises(ValueError):
            room.act('a', room.version - 1, 'stale', action)
        assert room.snapshot('a') == before
        version = room.version
        room.act('a', version, 'once', action)
        applied = room.snapshot('a')
        room.act('a', version, 'once', action)
        assert room.snapshot('a') == applied


def test_reaction_actor_is_private_but_all_pending_seats_keep_legal_controls(room):
    room, _ = room
    env = editable(room.table.env)
    env.phase = 'REACTION'
    env.last_discard = {'pid': 0, 'tile': 1}
    env.players[0].river = [1]
    env.players[2].hand = [1, 1]
    env.players[3].hand = [1, 1]
    env.step({'type': 'PASS'}, pid=1)
    for pid, sid in enumerate(('a', 'b', 'c', 'd')):
        state = room.snapshot(sid)
        assert state['actor'] is None
        assert state['last_discard']['pid'] == (0 - pid) % 4
        if pid in (2, 3):
            assert {'type': 'PONG'} in state['legal_actions']
        else:
            assert state['legal_actions'] == []
    assert room.table.actor() == 2  # Sequential clients still have a default seat.


def test_tentative_and_rejected_claims_never_reveal_hand_tiles(room):
    room, _ = room
    table = room.table
    env = editable(table.env)
    env.phase = 'REACTION'
    env.last_discard = {'pid': 0, 'tile': 1}
    env.players[0].river = [1]
    env.players[1].hand = [0, 2]
    env.players[2].hand = [1, 1]
    env.players[3].hand = []
    table.apply({'type': 'CHI', 'use': [0, 2]})
    assert room.snapshot('a')['events'] == []
    table.apply({'type': 'PONG'})
    assert table.events == [{'pid': 2, 'type': 'PONG', 'tile': 1, 'from_pid': 0}]
    assert room.snapshot('b')['events'] == [
        {'pid': 1, 'type': 'PONG', 'tile': 1, 'from_pid': 3}]


def test_concurrent_moves_apply_exactly_once(room):
    room, _ = room
    action, version = room.table.env.legal_actions(0)[0], room.version
    barrier = threading.Barrier(2)
    accepted = []

    def move(request_id):
        barrier.wait()
        with room.changed:
            try:
                room.act('a', version, request_id, action)
                accepted.append(request_id)
            except ValueError:
                pass

    threads = [threading.Thread(target=move, args=(str(i),)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(accepted) == 1


@pytest.mark.parametrize('seed', [12, 42, 99])
def test_four_players_complete_round_with_engine_parity_and_rotated_payments(seed):
    room = WebRoom('1234ABCD', 'a', WebTable(seed, human_pids={0, 1, 2, 3}))
    control = WebTable(seed, human_pids={0, 1, 2, 3})
    with room.changed:
        for sid in ('b', 'c', 'd'):
            room.join(sid)
        # Both use the same seeded hand; start does a fresh deal in normal play.
        room.started = True
        for index in range(1000):
            if room.table.env.done:
                break
            room.ready_at = 0
            pid = room.table.actor()
            action = room.table.bot.choose(room.table.env._obs(pid))
            room.act(room.seats[pid], room.version, str(index), action)
            control.apply(action)
            control.advance(auto_discard_ting=False)
            assert room.table.snapshot() == control.snapshot()
        assert room.table.env.done
        payments = room.table.settlement['payments']
        for viewer, sid in enumerate(room.seats):
            state = room.snapshot(sid)
            assert state['settlement']['payments'] == payments[viewer:] + payments[:viewer]
            for relative_pid, final in enumerate(state['final_hands']):
                original = room.table.env.players[(viewer + relative_pid) % 4]
                assert final['hand'] == original.hand
                assert final['drawn'] == original.drawn
                assert final['flowers'] == original.flowers
                for meld, actual in zip(original.melds, final['melds']):
                    assert actual['tiles'] == meld['tiles']
                    if 'from_pid' in meld:
                        assert actual['from_pid'] == (meld['from_pid'] - viewer) % 4

        totals = list(room.table.totals)
        room.table.settle()
        assert room.table.totals == totals
        with pytest.raises(ValueError):
            room.start('b', next_hand=True)
        room.start('a', next_hand=True)
        assert room.table.round == 2 and room.table.totals == totals


def test_shared_bot_delay_and_reconnect_grace(room):
    room, clock = room
    with room.changed:
        # A dropped player retains the seat; bot only starts after grace expires.
        clock[0] += 88
        room.tick(clock[0])
        assert room.table.events == []
        clock[0] += 3
        room.tick(clock[0])
        assert room.event == {'pid': 0, 'type': 'THINK'}
        assert room.snapshot('b')['display_event'] == {'pid': 3, 'type': 'THINK'}
        clock[0] += .3
        room.tick(clock[0])
        assert room.table.events == []
        room.join('a')  # Same identity resumes the same seat, even after a page reload.
        clock[0] += 1
        room.tick(clock[0])
        assert room.table.events == []
        assert room.snapshot('a')['legal_actions']
        clock[0] += 91
        room.tick(clock[0])
        assert room.table.events  # Bot now takes exactly one legal step.


def test_registry_room_capacity_join_lock_and_host_transfer():
    registry = RoomRegistry()
    room = registry.create('a', WebTable)
    for sid in ('b', 'c', 'd'):
        assert registry.join(sid, room.code) is room
    with pytest.raises(ValueError):
        registry.join('e', room.code)
    with room.changed:
        room.start('a')
        with pytest.raises(ValueError):
            room.join('e')
    registry.leave('b')
    assert room.owner == 'a'
    registry.leave('a')
    assert room.owner == 'c'
    names = [member['name'] for member in room.snapshot('c')['room']['members']]
    assert '你' not in names and '玩家 3' in names and '電腦玩家' in names
    with pytest.raises(ValueError):
        registry.get('a')


def test_scheduler_pauses_a_failing_room_and_keeps_serving_others(monkeypatch, caplog):
    now = 100.0
    monkeypatch.setattr('app.web_rooms.time.monotonic', lambda: now)
    registry = RoomRegistry()

    def make_table(**kwargs):
        return WebTable(42, **kwargs)

    bad = registry.create('a', make_table)
    good = registry.create('b', make_table)
    for member, room in [('a', bad), ('b', good)]:
        with room.changed:
            room.start(member)
    failed_versions = []

    def fail_bot(_pid):
        failed_versions.append(bad.version)
        raise RuntimeError('unexpected bot failure')

    monkeypatch.setattr(bad.table, 'choose_bot', fail_bot)
    stop = threading.Event()
    ticks = iter((191.0, 192.0))  # Both hosts are disconnected beyond the reconnect grace.

    def wait_for_tick(_timeout):
        nonlocal now
        next_tick = next(ticks, None)
        if next_tick is None:
            return True
        now = next_tick
        return False

    monkeypatch.setattr(stop, 'wait', wait_for_tick)
    registry.run(stop)

    assert bad.table.recording_error
    assert failed_versions == [bad.version - 1]
    assert not bad.table.events
    assert good.table.events
    assert caplog.text.count('Room tick failed') == 1


@pytest.mark.parametrize('stage', ['turn', 'thinking', 'reaction'])
def test_midgame_guest_takes_bot_seat_without_resetting_game(monkeypatch, stage):
    clock = [100.0]
    monkeypatch.setattr('app.web_rooms.time.monotonic', lambda: clock[0])
    registry = RoomRegistry()
    room = registry.create('a', WebTable)
    registry.join('b', room.code)
    registry.join('c', room.code)
    with room.changed:
        room.start('a')
        room.ready_at = 0
        env = editable(room.table.env)
        env.turn = 3
        env.players[3].drawn = draw_tile(env)
        room.table.totals = [1100, 1200, 900, 800]
        if stage == 'thinking':
            room.tick(clock[0])
            assert room.event == {'pid': 3, 'type': 'THINK'}
        elif stage == 'reaction':
            env.phase = 'REACTION'
            env.last_discard = {'pid': 0, 'tile': 1}
            env.players[0].river.append(1)
            env.players[3].hand = [1, 1]
            for pid in (1, 2):
                env.step({'type': 'PASS'}, pid=pid)
        before = [deepcopy(room.table.snapshot(pid)) for pid in range(4)]
        wall = list(env.wall)
        version = room.version
    assert registry.join('guest', room.code, '中途加入') is room
    before[3]['player_name'] = '中途加入'
    with room.changed:
        assert room.table.env is env
        assert room.seats == ['a', 'b', 'c', 'guest']
        assert registry.get('guest') is room
        assert room.version == version + 1
        assert [room.table.snapshot(pid) for pid in range(4)] == before
        assert env.wall == wall
        state = room.snapshot('guest')
        assert state['hand'] == env.players[3].hand
        assert state['drawn'] == env.players[3].drawn
        assert state['totals'] == [800, 1100, 1200, 900]
        assert state['room']['members'][0]['name'] == '中途加入'
        assert state['room']['members'][0]['human']
        assert state['legal_actions']
        clock[0] += 1
        room.tick(clock[0])
        assert [room.table.snapshot(pid) for pid in range(4)] == before
        if stage == 'thinking':
            assert not room.thinking and room.event is None and room.ready_at == 0
        action = room.snapshot('guest')['legal_actions'][0]
        room.act('guest', room.version, 'guest-first-move', action)
        assert room.table.snapshot(3) != before[3]


@pytest.mark.parametrize('stage', ['other_thinking', 'submitted_reaction'])
def test_bot_seat_handoff_preserves_other_thinking_and_submitted_responses(stage):
    registry = RoomRegistry()
    room = registry.create('a', lambda **kwargs: WebTable(7, **kwargs))
    registry.join('b', room.code)
    with room.changed:
        room.start('a')
        env = editable(room.table.env)
        if stage == 'other_thinking':
            env.turn = 3
            env.players[3].drawn = draw_tile(env)
            room.ready_at = 0
            room.tick(time.monotonic())
            assert room.event == {'pid': 3, 'type': 'THINK'}
        else:
            env.phase = 'REACTION'
            env.last_discard = {'pid': 0, 'tile': 1}
            env.players[0].river.append(1)
            env.players[3].hand = [1, 1]
            env.step({'type': 'PASS'}, pid=2)
            assert env.reaction_responses == {2: {'type': 'PASS'}}
        before = deepcopy(env.players)
        responses = deepcopy(env.reaction_responses)
        scheduled = (room.thinking, deepcopy(room.event), room.ready_at)
    registry.join('guest', room.code)
    with room.changed:
        assert room.seats == ['a', 'b', 'guest', None]
        assert env.players == before
        assert env.reaction_responses == responses
        assert (room.thinking, room.event, room.ready_at) == scheduled


@pytest.mark.parametrize('finished', [False, True])
def test_disconnected_host_transfers_to_online_member_without_losing_seat(room, finished):
    room, clock = room
    with room.changed:
        if finished:
            room.table.env.done = True
            room.table.env.winner = None
            room.table.settle()
        clock[0] += 88
        room.touch('b')
        room.tick(clock[0])
        assert room.owner == 'a'  # Still within reconnect grace.
        clock[0] += 2
        room.touch('b')
        room.tick(clock[0])
        assert room.owner == 'b' and room.snapshot('b')['room']['host']
        assert room.seats[0] == 'a'
        room.join('a')
        assert room.owner == 'b' and not room.snapshot('a')['room']['host']
        if finished:
            room.start('b', next_hand=True)
            assert not room.table.env.done and room.table.round == 2


@pytest.fixture
def online_server():
    class Handler(WebHandler):
        sessions = {}
        session_seen = {}
        rooms = RoomRegistry()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    stop = threading.Event()
    scheduler = threading.Thread(target=Handler.rooms.run, args=(stop,), daemon=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    scheduler.start()
    thread.start()
    yield server.server_address, Handler
    stop.set()
    server.shutdown()
    server.server_close()
    scheduler.join(timeout=2)
    thread.join(timeout=2)


def test_http_access_gate_covers_static_api_and_all_methods(online_server):
    address, handler = online_server
    handler.access_authorization = b'Basic ZnJpZW5kOnRlc3QtcGFzcw=='

    def request(method, path, authorization=''):
        connection = http.client.HTTPConnection(*address, timeout=3)
        connection.request(method, path, '{}' if method == 'POST' else None,
                           {'Authorization': authorization, 'Content-Type': 'application/json'})
        response = connection.getresponse()
        result = response.status, response.getheader('WWW-Authenticate'), response.read()
        connection.close()
        return result

    status, challenge, body = request('GET', '/')
    assert status == 200 and challenge is None and b'/access/login' in body
    assert request('HEAD', '/')[0] == 200
    for method, path in [('GET', '/app.js'),
                         ('GET', '/api/state'), ('GET', '/api/room/state'),
                         ('POST', '/api/rooms'), ('POST', '/api/action'), ('OPTIONS', '/')]:
        status, challenge, _ = request(method, path)
        assert status == 401 and challenge is None
    assert handler.sessions == {} and handler.rooms.rooms == {}
    assert request('GET', '/api/state', 'Basic wrong')[0] == 401
    assert request('GET', '/api/state', 'Basic \xff')[0] == 401
    for method, path in [('GET', '/'), ('HEAD', '/'), ('GET', '/api/state'),
                         ('POST', '/api/rooms')]:
        assert request(method, path, 'Basic ZnJpZW5kOnRlc3QtcGFzcw==')[0] == 200


def test_http_form_login_cookie_and_request_boundaries(online_server):
    address, handler = online_server
    handler.access_authorization = b'Basic ZnJpZW5kOnRlc3QtcGFzcw=='

    def request(method, path, body=None, cookie='', origin=None, host=None):
        headers = {'Content-Type': 'application/x-www-form-urlencoded', 'Cookie': cookie}
        if origin:
            headers['Origin'] = origin
        if host:
            headers['Host'] = host
        connection = http.client.HTTPConnection(*address, timeout=3)
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    status, headers, body = request('POST', '/access/login', 'password=wrong')
    assert status == 401 and 'WWW-Authenticate' not in headers and b'<form' in body
    assert 'Set-Cookie' not in headers and handler.sessions == {}
    assert request('POST', '/access/login', 'password=test-pass',
                   origin='https://other.example')[0] == 403
    assert request('POST', '/access/login', 'password=' + 'x' * 4096)[0] == 400
    status, headers, _ = request('POST', '/access/login', 'password=test-pass',
                                origin='https://table.example', host='table.example')
    assert status == 303 and headers['Location'] == '/'
    cookie = headers['Set-Cookie']
    flags = ('HttpOnly', 'SameSite=Strict', 'Secure', 'Max-Age=86400')
    assert all(flag in cookie for flag in flags)
    cookie = cookie.split(';')[0]
    assert request('GET', '/', cookie=cookie)[0] == 200
    assert request('GET', '/api/state', cookie=cookie)[0] == 200
    assert request('GET', '/api/state', cookie=cookie + 'x')[0] == 401
    expired_signature = hmac.new(handler.access_authorization, b'1', 'sha256').hexdigest()
    assert request('GET', '/api/state',
                   cookie=f'mahjong16_access_{address[1]}=1.{expired_signature}')[0] == 401
    assert request('GET', '/api/state', cookie=f'mahjong16_access_{address[1]}=123.\xff')[0] == 401


def test_login_returns_to_the_invited_room_even_after_a_wrong_passcode(online_server):
    address, handler = online_server
    handler.access_authorization = b'Basic ZnJpZW5kOnRlc3QtcGFzcw=='

    def request(method, path, form=None):
        connection = http.client.HTTPConnection(*address, timeout=3)
        connection.request(method, path, None if form is None else urlencode(form),
                           {'Content-Type': 'application/x-www-form-urlencoded'})
        response = connection.getresponse()
        body = response.read().decode()
        connection.close()
        field = re.search(r'name="next" value="([^"]*)"', body)
        return (response.status, response.getheader('Location'),
                field and html.unescape(field.group(1)))

    status, _, target = request('GET', '/?room=ABCD2345')
    assert status == 200
    status, _, target = request('POST', '/access/login', {'password': 'wrong', 'next': target})
    assert status == 401
    status, location, _ = request('POST', '/access/login',
                                  {'password': 'test-pass', 'next': target})
    assert (status, location) == (303, '/?room=ABCD2345')
    assert request('GET', '/?a="><script>&b=2')[2] == '/?a=%22%3E%3Cscript%3E&b=2'


@pytest.mark.parametrize('requested', [
    '', '/', '//evil.example/?room=A', '///evil.example', '/\\evil.example/?room=A',
    '\\\\evil.example', 'https://evil.example/?room=A', 'http:evil.example', 'javascript:alert(1)',
    '/api/state?room=A', '/%2f/evil.example', 'http://[', '\t//evil.example/?room=A',
    '/?room=' + 'A' * 2000,
])
def test_login_never_redirects_outside_the_table_page(requested):
    assert login_target(requested) == '/'


def test_login_target_cannot_add_a_response_header():
    assert login_target('/?room=A%0d%0aSet-Cookie:x=1') == '/?room=A%0D%0ASet-Cookie%3Ax%3D1'


def test_repeated_wrong_passcodes_block_every_login_path_but_not_signed_in_players(
        online_server, monkeypatch):
    address, handler = online_server
    handler.access_authorization = b'Basic ZnJpZW5kOnRlc3QtcGFzcw=='
    right_header = {'Authorization': 'Basic ZnJpZW5kOnRlc3QtcGFzcw=='}
    wrong_header = {'Authorization': 'Basic ZnJpZW5kOndyb25n'}
    now = [1000.0]
    monkeypatch.setattr('app.web.time.monotonic', lambda: now[0])

    def request(method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(*address, timeout=3)
        connection.request(method, path, body, {
            'Content-Type': 'application/x-www-form-urlencoded', **(headers or {})})
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read().decode()
        connection.close()
        return result

    def login(password):
        return request('POST', '/access/login', f'password={password}')

    # A successful login ends the run of wrong guesses.
    assert [login('wrong')[0] for _ in range(4)] == [401] * 4
    status, headers, _ = login('test-pass')
    assert status == 303
    signed_in = {'Cookie': headers['Set-Cookie'].split(';')[0]}
    # Credentials for an outer proxy are not passcode guesses.
    for _ in range(6):
        outer = {'Authorization': 'Basic b3RoZXI6eA=='}
        assert request('GET', '/api/state', headers=outer)[0] == 401

    # Guesses through the form and the header share one limit.
    assert [login('wrong')[0] for _ in range(3)] == [401] * 3
    assert request('GET', '/api/state', headers=wrong_header)[0] == 401
    status, headers, body = login('wrong')
    assert status == 429 and headers['Retry-After'] == '30' and '請等 30 秒' in body

    now[0] += 29
    status, headers, _ = login('test-pass')
    assert status == 429 and 'Set-Cookie' not in headers
    status, headers, _ = request('GET', '/api/state', headers=right_header)
    assert status == 429 and headers['Retry-After'] == '1'
    assert request('GET', '/api/state', headers=signed_in)[0] == 200

    now[0] += 1
    assert login('wrong')[0] == 401
    assert login('test-pass')[0] == 303


def test_changing_the_passcode_ends_existing_logins(online_server):
    address, handler = online_server
    handler.access_authorization = b'Basic ZnJpZW5kOnRlc3QtcGFzcw=='

    def request(method, path, body=None, cookie=''):
        connection = http.client.HTTPConnection(*address, timeout=3)
        connection.request(method, path, body, {
            'Content-Type': 'application/x-www-form-urlencoded', 'Cookie': cookie})
        response = connection.getresponse()
        response.read()
        connection.close()
        return response

    response = request('POST', '/access/login', 'password=test-pass')
    cookie = response.getheader('Set-Cookie').split(';')[0]
    assert request('GET', '/api/state', cookie=cookie).status == 200

    handler.access_authorization = b'Basic ZnJpZW5kOm5ldy1wYXNz'
    assert request('GET', '/api/state', cookie=cookie).status == 401


def test_http_static_files_hide_private_paths_and_outside_links(online_server, tmp_path,
                                                               monkeypatch):
    import app.web

    root = tmp_path / 'web'
    root.mkdir()
    (root / 'index.html').write_text('table')
    (root / '.env').write_text('SECRET')
    (root / 'assets').mkdir()
    (root / 'assets' / 'tile.svg').write_text('tile')
    secret = tmp_path / 'secret.txt'
    secret.write_text('SECRET')
    (root / 'linked.txt').symlink_to(secret)
    (root / 'nested').mkdir()
    (root / 'nested' / 'index.html').symlink_to(secret)
    monkeypatch.setattr(app.web, 'WEB_ROOT', root)
    address, _ = online_server
    for path, status in [('/', 200), ('/assets/tile.svg', 200), ('/assets/', 404),
                         ('/.env', 404), ('/%2eenv', 404), ('/linked.txt', 404),
                         ('/../secret.txt', 404), ('/nested/', 404)]:
        connection = http.client.HTTPConnection(*address, timeout=3)
        connection.request('GET', path)
        response = connection.getresponse()
        body = response.read()
        assert response.status == status and b'SECRET' not in body
        connection.close()


def test_http_invites_cookie_seat_auth_and_long_poll(online_server):
    address, handler = online_server

    def request(path, body=None, cookie='', origin=None):
        connection = http.client.HTTPConnection(*address, timeout=3)
        headers = {'Content-Type': 'application/json', 'Cookie': cookie}
        if origin:
            headers['Origin'] = origin
        connection.request('GET' if body is None else 'POST', path,
                           None if body is None else json.dumps(body), headers)
        response = connection.getresponse()
        payload = response.read()
        result = (json.loads(payload) if response.getheader('Content-Type', '').startswith(
            'application/json') else None)
        new_cookie = response.getheader('Set-Cookie', cookie).split(';')[0]
        status = response.status
        connection.close()
        return status, result, new_cookie

    status, state, host = request('/api/rooms', {'name': '麻雀雖小'})
    assert status == 200 and state['room']['host']
    assert state['room']['members'][0]['name'] == '麻雀雖小'
    assert state['hand'] == [] and state['drawn'] is None
    code = state['room']['code']
    cookies = [host]
    for index in range(3):
        status, guest, cookie = request('/api/room/join',
                                       {'code': code, 'name': f'碰碰胡椒粉{index}'})
        assert status == 200 and not guest['room']['host']
        assert guest['room']['members'][0]['name'] == f'碰碰胡椒粉{index}'
        cookies.append(cookie)
    assert len(set(cookies)) == 4
    assert state['auto_ting_discard'] is True
    status, preference, _ = request('/api/preferences', {'auto_ting_discard': False}, cookies[1])
    assert status == 200 and preference['auto_ting_discard'] is False
    assert request('/api/room/state', cookie=host)[1]['auto_ting_discard'] is True
    assert request('/api/preferences', {'auto_ting_discard': 'false'}, cookies[1])[0] == 400
    assert request('/api/preferences', {'auto_ting_discard': True}, cookies[1])[1]['auto_ting_discard']
    assert len(handler.sessions) == 4
    assert host.startswith(f'mahjong16_{address[1]}=')
    assert request('/api/room/name', {'name': '海底撈月餅'}, cookies[1])[0] == 404
    resumed = request('/api/room/join', {'code': code, 'name': '改名'}, cookies[1])[1]
    assert resumed['room']['members'][0]['name'] == '碰碰胡椒粉0'
    host_state = request('/api/room/state', cookie=host)[1]
    assert host_state['room']['members'][1]['name'] == '碰碰胡椒粉0'
    assert host_state['room']['members'][0]['name'] == '麻雀雖小'
    assert request('/api/room/name', {'name': '冒名'}, 'forged=seat')[0] == 404
    assert request('/api/room/start', {}, cookies[1])[0] == 400
    assert request('/api/room/start', {}, host, 'https://evil.example')[0] == 400
    assert request('/api/room/start', {}, host)[0] == 200
    assert request('/api/room/name', {'name': '改名'}, host)[0] == 404
    status, state, _ = request('/api/room/state', cookie=host)
    assert status == 200
    # Scheduler publishes when the opening delay ends, waking the pending request.
    _, state, _ = request(f"/api/room/state?after={state['version']}", cookie=host)
    assert state['legal_actions']
    action = state['legal_actions'][0]
    payload = {'version': state['version'], 'request_id': 'http-move', 'action': action}
    assert request('/api/room/action', payload, cookies[1])[0] == 400
    assert request('/api/room/action', payload, host)[0] == 200
    assert request('/api/state', cookie=cookies[1])[1]['room']['code'] == code
    room = handler.rooms.get(host.split('=')[1])
    assert request('/api/room/action', payload, host)[0] == 200
    assert request('/api/room/state', cookie='table=forged')[0] == 400
    # Independent cookie survives reconnect; the same viewer receives the same hand.
    for cookie in cookies:
        status, state, _ = request('/api/room/state', cookie=cookie)
        assert status == 200 and state['player'] == 0
    assert request('/api/room/leave', {}, cookies[3])[0] == 200
    with room.changed:
        before = deepcopy(room.table.snapshot(3))
    status, guest, replacement = request('/api/room/join',
                                         {'code': code, 'name': '接替電腦'})
    assert status == 200 and replacement not in cookies
    assert guest['hand'] == before['hand'] and guest['drawn'] == before['drawn']
    assert guest['melds'] == before['melds'] and guest['flowers'] == before['flowers']
    assert guest['room']['members'][0]['name'] == '接替電腦'
    assert guest['room']['members'][0]['human']
    before['player_name'] = '接替電腦'
    with room.changed:
        assert room.table.snapshot(3) == before


def test_names_are_consistent_across_viewers_and_reconnects():
    registry = RoomRegistry()
    room = registry.create('host', WebTable, ' 麻雀雖小 ')
    registry.join('guest', room.code, '海底撈月餅')
    assert room.snapshot('host')['room']['members'][1]['name'] == '海底撈月餅'
    assert room.snapshot('guest')['room']['members'][0]['name'] == '海底撈月餅'
    registry.join('guest', room.code, '改名')
    assert room.seats.count('guest') == 1
    assert room.names['guest'] == '海底撈月餅'
    with room.changed:
        assert room.names['host'] == '麻雀雖小'
        room.start('host')
        version = room.version
        room.join('guest', '重新改名')
        assert room.version == version
        assert room.snapshot('host')['room']['members'][1]['name'] == '海底撈月餅'
    registry.leave('guest')
    assert 'guest' not in room.names


def test_long_names_remain_complete_for_all_viewers():
    registry = RoomRegistry()
    name = '很長的玩家名字🌿' * 20
    room = registry.create('host', WebTable, name)
    registry.join('guest', room.code, name + '客人')
    assert room.snapshot('guest')['room']['members'][3]['name'] == name
    assert room.snapshot('host')['room']['members'][1]['name'] == name + '客人'


@pytest.mark.parametrize('name', [
    None, [], 1, '玩家\n名稱', '玩家\x00',
    '玩\u200b家',        # zero-width space (Cf)
    '\u202e家玩',        # right-to-left override (Cf)
    '玩家\u2066',        # left-to-right isolate (Cf)
    '玩家\ue000',        # private use (Co)
    '玩家\u2028名稱',    # line separator (Zl)
    '玩' * 201,          # beyond the generous length cap
])
def test_invalid_names_do_not_reserve_seats_or_replace_existing_names(name):
    registry = RoomRegistry()
    with pytest.raises(ValueError):
        registry.create('invalid', WebTable, name)
    assert not registry.rooms and not registry.memberships
    room = registry.create('host', WebTable, '麻雀雖小')
    with pytest.raises(ValueError):
        registry.join('guest', room.code, name)
    assert room.seats == ['host', None, None, None]
    assert 'guest' not in registry.memberships
    with pytest.raises(ValueError):
        registry.join('host', room.code, name)
    assert room.names['host'] == '麻雀雖小'


def test_name_at_length_cap_is_accepted():
    registry = RoomRegistry()
    room = registry.create('host', WebTable, '玩' * 200)
    assert room.names['host'] == '玩' * 200


def test_lobby_hides_all_tiles_and_drawn_flags_for_every_viewer():
    room = WebRoom('1234ABCD', 'host', WebTable(42, human_pids={0, 1, 2, 3}))
    with room.changed:
        for sid in ('guest1', 'guest2', 'guest3'):
            room.join(sid)
    room.table.env.players[0].drawn = 8
    for sid in room.seats:
        state = room.snapshot(sid)
        assert state['hand'] == [] and state['drawn'] is None
        assert all(player['count'] == 0 and not player['has_drawn']
                   for player in state['players'])
    assert room.table.env.players[0].drawn == 8
    with room.changed:
        room.start('host')
    for sid in room.seats:
        state = room.snapshot(sid)
        assert state['room']['started']
        assert state['players'][0]['count'] > 0
        assert state['players'][0]['has_drawn'] == (state['drawn'] is not None)
