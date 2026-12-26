"""Public tables through the loopback HTTP API and the real startup parser."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import sys
import threading

import pytest

from app import web
from tests.web.test_record_api import call
from tests.web.test_simultaneous_reactions import reaction_table


TOKEN = 'X-Mahjong16-Token'


@pytest.mark.parametrize('option,value', [
    ('--record-db', 'data/hands.sqlite3'),
    ('--access-password-file', 'secret'),
    ('--trusted-identity-issuer', 'issuer'),
])
def test_public_rejects_private_options(monkeypatch, capsys, option, value):
    monkeypatch.setattr(sys, 'argv', ['web', '--public', option, value])
    with pytest.raises(SystemExit) as error:
        web.main()
    assert error.value.code == 2
    line = capsys.readouterr().err.splitlines()[-1]
    assert '--public' in line and option in line


def test_public_startup_has_no_store(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'argv', ['web', '--public', '--port', '0',
                                      '--max-tables', '2', '--max-practice', '1',
                                      '--max-connections', '8',
                                      '--max-players', '3', '--max-tables-per-ip', '4',
                                      '--client-ip-header', 'X-Real-IP'])
    monkeypatch.setattr(web, 'load_advanced_ai', lambda: None)

    def serve(server):
        assert server.RequestHandlerClass.record_store is None
        assert server.max_connections == 8
        handler = server.RequestHandlerClass
        rooms = handler.rooms
        assert (rooms.max_rooms, rooms.max_practice, rooms.max_players) == (2, 1, 3)
        assert rooms.max_tables_per_ip == 4 and handler.client_ip_header == 'X-Real-IP'

    monkeypatch.setattr(ThreadingHTTPServer, 'serve_forever', serve)
    web.main()
    assert not list(tmp_path.iterdir())


@pytest.fixture
def now(monkeypatch):
    clock = [1000.]
    monkeypatch.setattr(web.time, 'monotonic', lambda: clock[0])
    return clock


@pytest.fixture
def public(request, now, monkeypatch, seats_in_order):
    table = web.WebTable
    monkeypatch.setattr(web, 'WebTable', lambda **kw: table(seed=7, **kw))
    handler = web.public_handler(**getattr(request, 'param', {}))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(.01,))
        thread.start()

        def api(path, body=None, token=None, headers=None, status=200):
            fields = dict(headers or {})
            if token is not None:
                fields[TOKEN] = token
            code, data, cookie = call(server.server_address, '/api/' + path,
                                      body=body, headers=fields)
            assert cookie is None
            assert code == status, data
            return data

        api.address = server.server_address
        api.rooms = handler.rooms
        try:
            yield api
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize('public', [{'max_players': 1}], indirect=True)
def test_only_successful_entry_issues_a_token(public, capsys):
    connection = HTTPConnection(*public.address)
    connection.request('GET', '/?room=ABCDEF01')
    response = connection.getresponse()
    assert response.getheader('Set-Cookie') is None
    assert b'data-public' in response.read()
    connection.close()
    for path in ['home', 'home', 'state', 'room/state']:
        result = public(path, status=200 if path == 'home' else 400)
        assert 'token' not in result
    for path in ['practice', 'rooms', 'room/join']:
        error = public(path, {}, 'unknown', status=401)
        assert error['code'] == 'public_token_expired'
    public('room/join', {'code': '00000000'}, status=400)
    public('rooms', {'name': '\x01'}, status=400)
    waiting = public('practice', {})
    token = waiting.pop('token')
    assert len(token) >= 32 and token not in str(waiting)
    cookie = {'Cookie': f'mahjong16_{public.address[1]}={token}'}
    public('state', headers=cookie, status=400)
    assert '玩家' in public('rooms', {}, status=400)['error']
    deal = public('start', {}, token)
    assert deal['hand'] and 'token' not in deal
    assert public('state?table=' + waiting['session_id'], token=token)['hand'] == deal['hand']
    for path in ['history', 'sessions', 'replay']:
        public(path, token=token, status=400)
    public('resume', {}, token, status=400)
    assert not capsys.readouterr().err


@pytest.mark.parametrize('public,path,limit,label', [
    ({'max_tables': 2}, 'rooms', 2, '牌桌'),
    ({}, 'rooms', 2, '來源'),
    ({'max_practice': 1}, 'practice', 1, '單人'),
    ({'max_players': 2}, 'room/join', 1, '玩家'),
], indirect=['public'])
def test_concurrent_admission(public, path, limit, label):
    body = {'code': public('rooms', {})['room']['code']} if path == 'room/join' else {}
    barrier = threading.Barrier(5)

    def enter(_):
        barrier.wait()
        return call(public.address, '/api/' + path, body=body)

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(enter, range(5)))
    assert sum(status == 200 for status, *_ in results) == limit
    assert all(label in data['error'] for status, data, _ in results if status != 200)


@pytest.mark.parametrize('public', [{'max_tables_per_ip': 6}], indirect=True)
def test_mixed_tables_and_rate_ignore_untrusted_headers(public, now):
    for i in range(5):
        public('practice' if i < 3 else 'rooms', {}, headers={'X-Real-IP': f'192.0.2.{i}'})
    now[0] += 59
    assert '開桌' in public('rooms', {}, status=429)['error']
    now[0] += 1
    public('rooms', {})
    assert '牌桌' in public('rooms', {}, status=400)['error']


@pytest.mark.parametrize('public', [{'client_ip_header': 'X-Real-IP'}], indirect=True)
def test_join_attempts_share_ipv6_prefix_and_invalid_proxy_bucket(public, now):
    def guess(headers, status=400):
        return public('room/join', {'code': '00000000'}, headers=headers, status=status)

    for i in range(10):
        guess({'X-Real-IP': f'2001:db8::1:{i}'})
        guess({} if i % 2 else {'X-Real-IP': 'invalid'})
    assert '加入' in guess({'X-Real-IP': '2001:db8::9'}, 429)['error']
    guess({'X-Real-IP': '2001:db8:0:1::1'})
    guess({'X-Real-IP': '192.0.2.1, 192.0.2.2'}, 429)
    guess({'X-Real-IP': '192.0.2.1', 'x-real-ip': '192.0.2.2'}, 429)
    now[0] += 60
    guess({})


@pytest.mark.parametrize('public', [{'max_players': 1, 'max_tables': 1}], indirect=True)
@pytest.mark.parametrize('path', ['practice', 'rooms'])
@pytest.mark.parametrize('reason,seconds', [('waiting', 600), ('offline', 300), ('idle', 1200)])
def test_table_deadlines_release_slots(public, now, path, reason, seconds):
    token = public(path, {})['token']
    room = path == 'rooms'
    if reason != 'waiting':
        public('room/start' if room else 'start', {}, token)
    state = 'room/state' if room else 'state'
    if reason != 'offline':
        for _ in range(seconds // 100 - 1):
            now[0] += 100
            public(state, token=token)
        now[0] += 99
        public(state, token=token)
        if reason == 'waiting':
            public('player/name', {'name': '等待中'}, token)
        now[0] += 1
    else:
        now[0] += seconds
    assert public(state, token=token, status=401)['code'] == 'public_token_expired'
    assert public(path, {})['token'] != token


@pytest.mark.parametrize('public', [{'max_players': 4}], indirect=True)
def test_takeover_drops_old_identity_and_private_preferences(public, now, capsys):
    host = public('rooms', {'name': '原房主'})
    code = host['room']['code']
    old = host.pop('token')
    guests = [public('room/join', {'code': code})['token'] for _ in range(3)]
    public('room/start', {}, old)
    public('preferences', {'auto_ting_discard': False}, old)
    now[0] += 90
    state = public('room/state?room=' + code, token=guests[0])
    assert state['room']['members'][3]['bot_controlled']
    assert old not in str(state)
    now[0] += 209
    for token in guests:
        public('room/state', token=token)
    public('room/join', {'code': code}, status=400)
    now[0] += 1
    new = public('room/join', {'code': code, 'name': '新玩家'})
    assert new['seat_ids'][0] == 0 and new['hand']
    assert new['auto_ting_discard'] and new['player_name'] == '新玩家'
    assert old not in str(new) and '原房主' not in str(new)
    assert new['token'] not in str(public('room/state', token=guests[1]))
    assert public('home', token=old, status=401)['code'] == 'public_token_expired'
    public('room/leave', {}, new['token'])
    public('state', token=new['token'], status=401)
    assert not capsys.readouterr().err


def test_practice_retry_keeps_original_waiting_deadline(public, now):
    waiting = public('practice', {})
    for _ in range(2):
        now[0] += 200
        retry = public('practice', {}, waiting['token'])
        assert retry['session_id'] == waiting['session_id']
        assert 'token' not in retry
    now[0] += 200
    public('state', token=waiting['token'], status=401)


@pytest.mark.parametrize('public', [{'max_tables': 1, 'max_players': 1}], indirect=True)
def test_switch_requires_success_then_invalidates_practice(public):
    token = public('practice', {})['token']
    public('room/join', {'code': 'FFFFFFFF'}, token, status=400)
    assert public('state', token=token)['waiting']
    room = public('rooms', {}, token)
    public('home', token=token, status=401)
    public('start', {}, room['token'], status=400)
    public('room/leave', {}, room['token'])
    assert public('practice', {})['waiting']


def test_long_poll_releases_lock_and_expires_with_room(public, now, monkeypatch):
    host = public('rooms', {})
    token = host['token']
    room = public.rooms.get(token)
    waiting = threading.Event()
    wait = room.changed.wait

    def on_wait(timeout):
        waiting.set()
        return wait(timeout)

    monkeypatch.setattr(room.changed, 'wait', on_wait)
    with ThreadPoolExecutor(max_workers=1) as pool:
        poll = pool.submit(call, public.address, f"/api/room/state?after={host['version']}",
                           headers={TOKEN: token})
        assert waiting.wait(2)
        now[0] += 300
        assert public('rooms', {})['room']['host']
        status, data, _ = poll.result(timeout=2)
        assert status == 401 and data['code'] == 'public_token_expired'


@pytest.mark.parametrize('public', [{'client_ip_header': 'X-Real-IP'}], indirect=True)
def test_limiter_keeps_live_buckets_and_reclaims_expired_ones(public, now, monkeypatch):
    monkeypatch.setattr(public.rooms, 'MAX_BUCKETS', 2)
    for i, status in [(1, 400), (2, 400), (3, 429)]:
        public('room/join', {'code': 'FFFFFFFF'}, headers={'X-Real-IP': f'192.0.2.{i}'},
               status=status)
    now[0] += 60
    public('room/join', {'code': 'FFFFFFFF'}, headers={'X-Real-IP': '192.0.2.3'}, status=400)


def test_replacement_does_not_see_pending_private_response(public):
    host = public('rooms', {})
    invite = {'code': host['room']['code']}
    old = public('room/join', invite)['token']
    public('room/start', {}, host['token'])
    room = public.rooms.get(old)
    with room.changed:
        room.table.env = reaction_table(hu=True).env
        room.ready_at = 0
    action = {'type': 'CHI', 'use': [0, 2]}
    reply = public('room/action', {'action': action, 'request_id': 'private',
                                   'version': room.version}, old)
    assert reply['reaction_choice'] == action
    public('room/leave', {}, old)
    new = public('room/join', invite)
    assert new['reaction_choice'] is None and not new['legal_actions']
    assert public('state', token=new['token'])['reaction_choice'] is None


def test_scheduler_drops_tables_without_requests_and_bot_moves_do_not_count(public, now):
    token = public('rooms', {})['token']
    public('room/start', {}, token)
    stop = threading.Event()

    def tick():
        ticks = iter((False, True))
        stop.wait = lambda timeout: next(ticks)
        public.rooms.run(stop)

    now[0] += 90
    tick()
    now[0] += 1
    tick()
    assert public('room/state', token=token)['events']
    for _ in range(5):
        now[0] += 200
        public('room/state', token=token)
    now[0] += 109
    tick()
    assert not public.rooms.rooms and not public.rooms.memberships
    public('state', token=token, status=401)
    public('practice', {})
    now[0] += 300
    tick()
    assert not public.rooms.practice and not public.rooms.activity


def test_default_startup_uses_private_store(monkeypatch, tmp_path):
    class Handler(web.WebHandler):
        pass

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'argv', ['web', '--port', '0'])
    monkeypatch.setattr(web, 'WebHandler', Handler)
    monkeypatch.setattr(web, 'load_advanced_ai', lambda: None)

    def serve(server):
        assert server.RequestHandlerClass is Handler
        assert Handler.record_store is not None

    monkeypatch.setattr(ThreadingHTTPServer, 'serve_forever', serve)
    web.main()
    assert (tmp_path / 'data' / 'hands.sqlite3').is_file()


def test_human_leave_renews_idle_deadline_for_remaining_player(public, now):
    host = public('rooms', {})
    guest = public('room/join', {'code': host['room']['code']})['token']
    public('room/start', {}, host['token'])
    for _ in range(5):
        now[0] += 200
        for token in (host['token'], guest):
            public('room/state', token=token)
    public('room/leave', {}, guest)
    now[0] += 200
    assert public('room/state', token=host['token'])['room']['host']


@pytest.mark.parametrize('public', [{'client_ip_header': 'X-IP'}], indirect=True)
def test_creator_quota_survives_host_transfer_and_releases_on_cleanup(public, now):
    a = {'X-IP': '192.0.2.1'}
    b = {'X-IP': '192.0.2.2'}
    solo = public('practice', {}, headers=a)
    host = public('rooms', {}, headers=a)
    public('room/start', {}, host['token'], b)
    invite = {'code': host['room']['code']}
    public('room/join', invite, headers=a)
    guest = public('room/join', invite, headers=b)
    public('room/leave', {}, host['token'], a)
    assert '來源' in public('rooms', {}, headers={'X-IP': '::ffff:192.0.2.1'}, status=400)['error']
    public('rooms', {}, solo['token'], a)
    public('practice', {}, headers=b)
    now[0] += 200
    public('room/state', token=guest['token'], headers=b)
    now[0] += 100
    public('practice', {}, headers=a)
    public('rooms', {}, headers=a, status=400)


def test_practice_heartbeat_and_reopening_after_completed_hand(public, now):
    token = public('practice', {})['token']
    public('start', {}, token)
    for _ in range(22):
        now[0] += 30
        public('home', token=token)
    table = public.rooms.practice[token]
    while not table.env.done:
        table.act(table.bot.choose(table.env._obs(0)))
    assert public('new', {}, token)['waiting']
    for _ in range(3):
        now[0] += 199
        assert public('state', token=token)['waiting']
    now[0] += 3
    public('state', token=token, status=401)


def test_stale_practice_decision_and_search_cancellation(public):
    from tests.web.test_seat_ai import Decisions

    token = public('practice', {})['token']
    table = public.rooms.practice[token]
    table.ai_service = Decisions()
    public('ai', {'levels': ['advanced'] * 4}, token)
    first = public('start', {}, token)
    assert first['decision_token']
    header = {'X-Mahjong16-Decision': first['decision_token']}
    action = next(a for a in first['legal_actions'] if a['type'] == 'DISCARD')
    state = public('action', action, token, header)
    assert state['ai_pending']
    table.cancel_ai()
    while state['ai_pending']:
        obs, search = table.ai_service.jobs[-1]
        search.future.set_result(table.bot.choose(obs))
        state = public('state', token=token)
    assert state['decision_token'] != first['decision_token']
    move = state['legal_actions'][0]
    assert '其他分頁' in public('action', move, token, header, status=400)['error']
    table.cancel_ai()
    public('action', move, token, {'X-Mahjong16-Decision': state['decision_token']})


def test_public_error_logs_omit_request_and_exception_details(public, capsys, caplog):
    private = '127.0.0.1 ABCD1234'
    connection = HTTPConnection(*public.address)
    connection.request('GET', '/missing?room=ABCD1234')
    assert connection.getresponse().status == 404
    connection.close()
    assert not capsys.readouterr().err
    with web.PublicServer(('127.0.0.1', 0), web.public_handler()) as server:
        try:
            raise RuntimeError(private)
        except RuntimeError:
            server.handle_error(None, public.address)
    assert 'RuntimeError' in caplog.text
    assert all(value not in caplog.text for value in [*private.split(), 'Traceback'])
    caplog.clear()
    for gone in (BrokenPipeError, TimeoutError):
        try:
            raise gone
        except OSError:
            server.handle_error(None, public.address)
    assert not caplog.text


def test_public_tick_log_omits_room_code_and_address(public, monkeypatch, now, caplog):
    token = public('rooms', {})['token']
    room = public.rooms.get(token)

    def fail(_):
        raise RuntimeError(f'127.0.0.1 {room.code}')

    monkeypatch.setattr(room, 'tick', fail)
    public.rooms.expire(now[0], tick=True)
    assert room.table.recording_error and caplog.text
    assert room.code not in caplog.text and '127.0.0.1' not in caplog.text


@pytest.mark.parametrize('path', ['start', 'room/start'])
def test_slow_deal_does_not_block_other_tables_or_race_cleanup(public, now, monkeypatch, path):
    solo = public('practice', {})['token']
    host = public('rooms', {})['token']
    slow, fast = (solo, host) if path == 'start' else (host, solo)
    table = public.rooms.practice[solo] if slow == solo else public.rooms.get(host).table
    entered, release = threading.Event(), threading.Event()
    advance = table.advance

    def blocked(*args, **kwargs):
        entered.set()
        assert release.wait(3)
        advance(*args, **kwargs)

    monkeypatch.setattr(table, 'advance', blocked)
    now[0] += 299
    public('state', token=fast)
    with ThreadPoolExecutor(3) as pool:
        deal = pool.submit(public, path, {}, slow)
        try:
            assert entered.wait(1)
            now[0] += 2
            pool.submit(public.rooms.expire, now[0], tick=True).result(1)
            home = pool.submit(public, 'home')
            state = pool.submit(public, 'state', token=fast)
            assert home.result(1)['can_start_practice']
            assert state.result(1)['waiting']
            assert table in public.rooms.activity
        finally:
            release.set()
        assert deal.result(1)['hand']
    assert public('state', token=slow)['hand']


def test_new_poll_replaces_only_its_own_seat(public, monkeypatch):
    host = public('rooms', {})
    guest = public('room/join', {'code': host['room']['code']})
    room = public.rooms.get(host['token'])
    path = f"room/state?after={guest['version']}"
    waiting = threading.Event()
    wait = room.changed.wait

    def on_wait(timeout):
        waiting.set()
        return wait(timeout)

    monkeypatch.setattr(room.changed, 'wait', on_wait)
    with ThreadPoolExecutor(3) as pool:
        def poll(player):
            waiting.clear()
            result = pool.submit(public, path, token=player['token'])
            assert waiting.wait(1)
            return result

        try:
            other = poll(guest)
            old = poll(host)
            new = poll(host)
            assert old.result(1)['poll_retry']
            assert public(path + '&passive=1', token=host['token'])['poll_retry']
            assert not new.done() and not other.done()
        finally:
            public('player/name', {'name': '房主'}, host['token'])
        for result in (new, other):
            assert result.result(1)['version'] > guest['version']


def test_public_headers_and_cache(public):
    def get(path, **headers):
        client = HTTPConnection(*public.address, timeout=2)
        try:
            client.request('GET', path, headers=headers)
            reply = client.getresponse()
            reply.read()
            assert reply.getheader('X-Content-Type-Options') == 'nosniff'
            assert reply.getheader('Referrer-Policy') == 'no-referrer'
            csp = reply.getheader('Content-Security-Policy')
            assert "frame-ancestors 'none'" in csp and "default-src 'self'" in csp
            assert 'unsafe-inline' not in csp and 'blob:' in csp and 'data:' in csp
            return reply.status, reply.getheader('Cache-Control'), reply.getheader('Last-Modified')
        finally:
            client.close()

    for path, status in [('/?v=1', 200), ('/index.html', 200), ('/api/home?v=2', 200),
                         ('/api/state', 400), ('/missing?v=1', 404)]:
        assert get(path)[:2] == (status, 'no-store')
    status, cache, modified = get('/app.js')
    assert (status, cache) == (200, 'no-cache')
    assert get('/app.js', **{'If-Modified-Since': modified})[:2] == (304, 'no-cache')
    assert 'private, max-age=31536000, immutable' in get('/app.js?v=wide-44')[1]


def test_room_construction_does_not_block_live_tables(public, monkeypatch):
    token = public('practice', {})['token']
    construct = web.WebTable
    entered, release = threading.Event(), threading.Event()

    def slow_room(**kwargs):
        entered.set()
        assert release.wait(3)
        return construct(**kwargs)

    monkeypatch.setattr(web, 'WebTable', slow_room)
    with ThreadPoolExecutor(2) as pool:
        room = pool.submit(public, 'rooms', {})
        try:
            assert entered.wait(1)
            assert pool.submit(public, 'state', token=token).result(1)['waiting']
        finally:
            release.set()
        assert room.result(1)['room']['host']
