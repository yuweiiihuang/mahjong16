"""Loopback limits, request deadlines and process shutdown."""
from concurrent.futures import ThreadPoolExecutor
import gc
import random
from select import select
import signal
import socket
import subprocess
import sys
import threading
import time
import tracemalloc

import pytest

from app import web
from app.hand_store import stored_hand, stored_hands
from tests.web.test_record_api import call

TOKEN = 'X-Mahjong16-Token'


@pytest.fixture
def server():
    with web.PublicServer(('127.0.0.1', 0), web.public_handler()) as httpd:
        httpd.max_connections = 2
        httpd.request_timeout = .4
        thread = threading.Thread(target=httpd.serve_forever, args=(.01,))
        thread.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join()


def test_full_server_refuses_before_starting_worker_and_reuses_slot(server, monkeypatch):
    server.request_timeout = 3
    address = server.server_address
    started = []
    full = threading.Event()
    finish = server.finish_request

    def worker(*args):
        started.append(True)
        if len(started) == 2:
            full.set()
        finish(*args)

    monkeypatch.setattr(server, 'finish_request', worker)
    with socket.create_connection(address, 1) as first, socket.create_connection(address, 1):
        assert full.wait(1)
        for _ in range(3):
            with socket.create_connection(address, .5) as extra:
                assert not extra.recv(1)
        assert len(started) == 2
        first.sendall(b'GET / HTTP/1.0\r\n\r\n')
        while first.recv(8192):
            pass
        assert call(address, '/api/home')[0] == 200


@pytest.mark.parametrize('prefix', [
    b'GET /',
    b'GET / HTTP/1.0\r\nX-Test: ',
    b'POST /api/rooms HTTP/1.0\r\nContent-Type: application/json\r\nContent-Length: 40\r\n\r\n{',
])
def test_dripping_bytes_cannot_extend_request_deadline(server, prefix):
    with socket.create_connection(server.server_address, .6) as client:
        client.sendall(prefix)
        for _ in range(8):
            if select([client], [], [], .1)[0]:
                assert not client.recv(512).startswith(b'HTTP/1.0 200')
                break
            client.sendall(b'x')
        else:
            pytest.fail('A trickle kept the request open beyond the total budget')
    assert not server.RequestHandlerClass.rooms.rooms


def test_response_budget_starts_at_first_write_and_covers_all_chunks(monkeypatch):
    now = 100.
    monkeypatch.setattr(time, 'monotonic', lambda: now)
    with web.PublicServer(('127.0.0.1', 0), web.public_handler()) as httpd:
        with socket.create_connection(httpd.server_address, 1) as client:
            connection, _ = httpd.get_request()
            with connection:
                now += 20
                connection.sendall(b'a')
                now += 6
                connection.sendall(b'b')
                now += 5
                with pytest.raises(TimeoutError):
                    connection.sendall(b'c')
                assert client.recv(1) + client.recv(1) == b'ab'


def test_long_poll_outlives_read_deadline_and_reserves_capacity(server, monkeypatch):
    address = server.server_address
    host = call(address, '/api/rooms', body={})[1]
    guest = call(address, '/api/room/join', body={'code': host['room']['code']})[1]
    path = f"/api/room/state?after={guest['version']}"
    room = server.RequestHandlerClass.rooms.get(host['token'])
    waiting = threading.Event()
    wait = room.changed.wait

    def on_wait(timeout):
        waiting.set()
        return wait(timeout)

    monkeypatch.setattr(room.changed, 'wait', on_wait)
    with ThreadPoolExecutor(2) as pool:
        poll = pool.submit(call, address, path, headers={TOKEN: host['token']})
        try:
            assert waiting.wait(1)
            overflow = pool.submit(call, address, path, headers={TOKEN: guest['token']})
            assert overflow.result(1)[1]['poll_retry']
            assert call(address, '/api/home')[0] == 200
            with pytest.raises(TimeoutError):
                poll.result(.5)
        finally:
            with room.changed:
                room.publish()
        assert poll.result(1)[1]['version'] == guest['version'] + 1


@pytest.mark.parametrize('public', [True, False])
@pytest.mark.parametrize('sig', [signal.SIGTERM, signal.SIGINT])
def test_signal_drains_poll_and_partial_request(public, sig, tmp_path):
    db = tmp_path / 'hands.sqlite3'
    options = ['--public'] if public else ['--record-db', str(db)]
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        address = probe.getsockname()
    command = [sys.executable, '-m', 'app.web', '--port', str(address[1]), *options]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as child:
        try:
            assert child.stdout.readline()
            status, host, cookie = call(address, '/api/rooms', body={})
            assert status == 200
            if not public:
                _, _, practice = call(address, '/api/practice', body={})
                assert call(address, '/api/start', practice, {})[0] == 200
            auth = f"{TOKEN}: {host['token']}" if public else f"Cookie: {cookie}"
            with socket.create_connection(address, .15) as poll, socket.create_connection(address):
                path = f"/api/room/state?after={host['version']}"
                poll.sendall(f'GET {path} HTTP/1.0\r\n{auth}\r\n\r\n'.encode())
                with pytest.raises(TimeoutError):
                    poll.recv(1)
                child.send_signal(sig)
                assert child.wait(timeout=4.9) == 0
        finally:
            if child.poll() is None:
                child.kill()
    if not public:
        hand, = stored_hands(db)
        assert hand['status'] == 'active'
        web.replay_hand(stored_hand(db, hand['hand_id']))


def test_anonymous_reads_and_random_tokens_leave_no_identity_or_retained_requests():
    handler = web.public_handler(max_players=1)
    rng = random.Random(7)
    seen = handler.session_seen.copy()
    with web.PublicServer(('127.0.0.1', 0), handler) as httpd:
        def batch(size):
            for i in range(size):
                header = f'{TOKEN}: {rng.randbytes(32).hex()}\r\n' if i % 2 else ''
                client, peer = socket.socketpair()
                with client, peer:
                    client.sendall(f'GET /api/home HTTP/1.0\r\n{header}\r\n'.encode())
                    httpd.finish_request(peer, ('127.0.0.1', 1234))
                    reply = client.recv(4096)
                    assert reply.split()[1] == (b'401' if header else b'200')
                    assert b'Set-Cookie' not in reply and b'"token"' not in reply
            gc.collect()
            return tracemalloc.get_traced_memory()[0]

        tracemalloc.start()
        try:
            warm = batch(200)
            assert batch(4000) - warm < 128 * 1024
        finally:
            tracemalloc.stop()
    rooms = handler.rooms
    assert not (rooms.rooms or rooms.practice or rooms.memberships or rooms.activity)
    assert not rooms.attempts and handler.session_seen == seen


def test_failed_thread_start_releases_slot_and_does_not_break_shutdown(monkeypatch):
    with web.PublicServer(('127.0.0.1', 0), web.public_handler()) as httpd:
        httpd.daemon_threads = False
        httpd.max_connections = 1
        with socket.create_connection(httpd.server_address, 1) as client:
            with monkeypatch.context() as patch:
                def fail(thread):
                    raise RuntimeError('thread limit')

                patch.setattr(threading.Thread, 'start', fail)
                httpd.handle_request()
            assert client.recv(1) == b''
            assert not httpd.connections
