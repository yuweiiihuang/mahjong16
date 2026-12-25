"""Durable single-player sessions cannot discard a deal or rewind another session."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest

from app.hand_store import HandStore, stored_hands
from app.web import WebTable
from domain.gameplay.recording import private_state
from tests.web.test_record_api import call, server

pytestmark = pytest.mark.usefixtures('seats_in_order')


def test_home_is_read_only_and_explicit_table_reload_preserves_the_deal(tmp_path):
    with server(tmp_path / 'hands.sqlite3', waiting=True) as (address, handler, store):
        status, home, cookie = call(address, '/api/home')
        assert status == 200 and home['can_start_practice'] and home['practice'] is None
        cookie = cookie.split(';')[0]
        sid = cookie.partition('=')[2]
        assert handler.sessions[sid] is None and not stored_hands(store.path)
        status, waiting, _ = call(address, '/api/practice', cookie, {})
        assert status == 200 and waiting['waiting'] and not stored_hands(store.path)
        table_id = waiting['session_id']
        path = f'/api/state?table={table_id}'
        assert call(address, path, cookie)[1]['session_id'] == table_id
        assert call(address, '/api/practice', cookie, {})[1]['session_id'] == table_id
        handler.sessions.clear()  # A setup page can stay open through a process restart.
        handler.session_seen.clear()
        status, started, _ = call(address, '/api/start', cookie, {},
                                  {'X-Mahjong16-Session': table_id})
        assert status == 200 and started['session_id'] == table_id
        deal = private_state(handler.sessions[sid].env)
        handler.sessions.clear()
        handler.session_seen.clear()
        status, home, _ = call(address, '/api/home', cookie)
        assert status == 200 and not home['can_start_practice']
        assert home['practice']['id'] == table_id and 'hand' not in home['practice']
        assert handler.sessions[sid] is None
        assert call(address, '/api/practice', cookie, {})[0] == 400
        assert call(address, '/api/state?table=invalid', cookie)[0] == 400
        assert call(address, '/api/preferences', cookie, {'auto_ting_discard': False},
                    {'X-Mahjong16-Session': 'invalid'})[0] == 400
        # Tabs left open across the rename still send the old header name.
        assert call(address, '/api/preferences', cookie, {'auto_ting_discard': False},
                    {'X-Qinghe-Session': 'invalid'})[0] == 400
        assert handler.sessions[sid] is None
        assert call(address, path, cookie)[1]['session_id'] == table_id
        assert private_state(handler.sessions[sid].env) == deal
        assert len(stored_hands(store.path)) == 1


def finish(table):
    while not table.env.done:
        table.act(table.bot.choose(table.env._obs(0)))


def test_new_session_gate_switching_and_restart(tmp_path):
    path = tmp_path / 'hands.sqlite3'
    with server(path) as (address, handler, store):
        _, initial, cookie = call(address, '/api/state')
        cookie = cookie.split(';')[0]
        sid = cookie.partition('=')[2]
        first_id = initial['session_id']
        initial_private = private_state(handler.sessions[sid].env)
        assert call(address, '/api/new', cookie, {})[0] == 400
        assert private_state(handler.sessions[sid].env) == initial_private
        finish(handler.sessions[sid])
        first_totals = list(handler.sessions[sid].totals)
        _, result, _ = call(address, '/api/sessions', cookie)
        first = result['sessions'][0]
        assert first['id'] == first_id and first['established']
        # Concurrent requests may create only one new first hand.
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: call(address, '/api/new', cookie, {}), range(2)))
        assert sorted(response[0] for response in responses) == [200, 400]
        assert call(address, '/api/start', cookie, {})[0] == 200
        second = handler.sessions[sid]
        second_id = second.table_id
        second_private = private_state(second.env)
        assert second_id != first_id and second.totals == [1000] * 4
        assert len(stored_hands(path)) == 2
        action = next(a for a in second.snapshot()['legal_actions'] if a['type'] == 'DISCARD')
        assert call(address, '/api/action', cookie, action,
                    {'X-Mahjong16-Session': first_id})[0] == 400
        assert private_state(second.env) == second_private
        # Return to finished A: unfinished B must still block creating C.
        assert call(address, '/api/resume', cookie, {'hand_id': first['hand_id']})[0] == 200
        assert call(address, '/api/new', cookie, {})[0] == 400
        _, result, _ = call(address, '/api/sessions', cookie)
        assert len(result['sessions']) == 2
        assert all(item['resumable'] for item in result['sessions'])
        b = next(item for item in result['sessions'] if item['id'] == second_id)
        assert not b['established'] and b['completed_hands'] == 0
        assert call(address, '/api/resume', cookie, {'hand_id': b['hand_id']})[0] == 200
        assert private_state(handler.sessions[sid].env) == second_private
        # Forgetting in-memory connections must not create a third session.
        handler.sessions.clear()
        handler.session_seen.clear()
        _, returned, _ = call(address, '/api/state', cookie)
        assert returned['session_id'] == second_id
        assert private_state(handler.sessions[sid].env) == second_private
        assert len(stored_hands(path)) == 2
        # Select A durably before a real process/store restart.
        assert call(address, '/api/resume', cookie, {'hand_id': first['hand_id']})[0] == 200
    with server(path) as (address, handler, store):
        # A cookie from before the rename keeps the player; the test server also chose a new port.
        cookie = f'qinghe_{address[1]}={sid}'
        _, returned, reissued = call(address, '/api/state', cookie)
        assert reissued.startswith(f'mahjong16_{address[1]}={sid};')
        cookie = f'mahjong16_{address[1]}={sid}'
        assert returned['session_id'] == first_id
        assert returned['totals'] == first_totals
        assert len(stored_hands(path)) == 2
        _, next_hand, _ = call(address, '/api/next', cookie, {})
        assert next_hand['session_id'] == first_id and next_hand['round'] == 2
        assert next_hand['totals'] == first_totals
        assert call(address, '/api/resume', cookie, {'hand_id': first['hand_id']})[0] == 400


def test_session_statistics_include_old_hands_draws_and_enforce_ownership(tmp_path):
    with server(tmp_path / 'hands.sqlite3') as (address, handler, store):
        _, initial, cookie = call(address, '/api/state')
        cookie = cookie.split(';')[0]
        sid = cookie.partition('=')[2]
        table = handler.sessions[sid]
        # Summary fixtures deliberately lack replay recovery. No fake engine prefix is replayed.
        template = table.env.recorder.document()
        metadata = deepcopy(table.env.recorder.metadata)
        table_id = 'long-summary-session'
        metadata['table_id'] = table_id
        totals = [1000] * 4
        for index in range(1, 103):
            document = deepcopy(template)
            document['setup']['seat_winds'] = (
                ['W', 'N', 'E', 'S'] if index == 102 else ['E', 'S', 'W', 'N'])
            document.update(hand_id=f'summary-{index}', status='completed', settlement={
                'winner': 0 if index <= 101 else None,
                'win_source': 'RON' if index <= 101 else None,
                'payments': [30, -30, 0, 0] if index <= 101 else [0] * 4,
                'tai': [1, 0, 0, 0],
            })
            before = list(totals)
            totals = [a + b for a, b in zip(totals, document['settlement']['payments'])]
            metadata.update(hand_index=index, started_at=f'2099-01-01T00:{index:03d}',
                            totals_before=before, totals_after=totals,
                            settlement={'payer': 1 if index <= 101 else None})
            metadata.pop('recovery', None)
            store.save(document, metadata)
        _, detail, _ = call(address, '/api/session?session_id=' + table_id, cookie)
        assert detail['completed_hands'] == 102 and detail['established']
        assert detail['draws'] == 1 and len(detail['hands']) == 102
        assert len(detail['points']) == 103
        assert detail['totals'] == [4030, -2030, 1000, 1000]
        assert detail['points'][0]['totals'] == [1000] * 4
        assert detail['points'][-1]['totals'] == detail['totals']
        assert detail['seat_winds'] == ['W', 'N', 'E', 'S']
        assert detail['seats'][0]['wins'] == detail['seats'][0]['ron'] == 101
        assert detail['seats'][1]['deal_ins'] == 101
        assert detail['seats'][0]['net'] == 3030
        assert detail['seats'][0]['average_payment'] == 3030 / 102
        assert not detail['resumable']
        assert not {'setup', 'steps', 'recovery', 'initial_state'} & detail.keys()
        _, recent, _ = call(address, '/api/history', cookie)
        assert len(recent['hands']) == 100  # Different contract, never used for aggregates.
        _, sessions, _ = call(address, '/api/sessions', cookie)
        assert len(sessions['sessions']) == 2
        assert any(item['id'] == initial['session_id'] for item in sessions['sessions'])
        _, _, stranger = call(address, '/api/state')
        stranger = stranger.split(';')[0]
        assert call(address, '/api/session?session_id=' + table_id, stranger)[0] == 400
        _, strangers, _ = call(address, '/api/sessions', stranger)
        assert all(item['id'] != table_id for item in strangers['sessions'])
        # A first zero-payment draw establishes a session even without a changed score.
        draw = deepcopy(document)
        draw['hand_id'] = 'draw-only'
        metadata.update(table_id='draw-session', hand_index=1,
                        totals_before=[1000] * 4, totals_after=[1000] * 4)
        store.save(draw, metadata)
        _, draw_session, _ = call(address, '/api/session?session_id=draw-session', cookie)
        assert draw_session['established'] and draw_session['completed_hands'] == 1
        assert draw_session['totals'] == [1000] * 4 and draw_session['draws'] == 1


def test_legacy_records_do_not_block_entering_or_starting_new_sessions(tmp_path):
    with server(tmp_path / 'hands.sqlite3') as (address, handler, store):
        _, _, cookie = call(address, '/api/state')
        cookie = cookie.split(';')[0]
        sid = cookie.partition('=')[2]
        legacy_table = handler.sessions[sid]
        document = legacy_table.env.recorder.document()
        metadata = deepcopy(legacy_table.env.recorder.metadata)
        metadata.pop('recovery')  # The production version before resumable sessions.
        store.save(document, metadata)
        player_id = metadata['players'][0]['player_id']
        legacy = store.player_records(player_id, hand_id=document['hand_id'])[0]
        handler.sessions.clear()
        handler.session_seen.clear()
        status, current, _ = call(address, '/api/state', cookie)
        assert status == 200
        assert current['session_id'] != metadata['table_id']
        assert store.player_records(player_id, hand_id=document['hand_id'])[0] == legacy
        assert call(address, '/api/resume', cookie, {'hand_id': document['hand_id']})[0] == 400
        assert call(address, '/api/new', cookie, {})[0] == 400
        finish(handler.sessions[sid])
        assert call(address, '/api/new', cookie, {})[0] == 200
        assert call(address, '/api/start', cookie, {})[0] == 200
        assert len(stored_hands(store.path)) == 3


def test_unknown_recovery_version_cannot_silently_replace_a_saved_deal(tmp_path):
    with server(tmp_path / 'hands.sqlite3') as (address, handler, store):
        _, _, cookie = call(address, '/api/state')
        cookie = cookie.split(';')[0]
        sid = cookie.partition('=')[2]
        table = handler.sessions[sid]
        document = table.env.recorder.document()
        metadata = deepcopy(table.env.recorder.metadata)
        metadata['recovery']['version'] = 2
        store.save(document, metadata)
        handler.sessions.clear()
        handler.session_seen.clear()
        assert call(address, '/api/state', cookie)[0] == 400
        assert len(stored_hands(store.path)) == 1


@pytest.mark.parametrize('reason', ['before_rules_versions', 'replay_differs'])
@pytest.mark.parametrize('other_unfinished', [False, True])
def test_incompatible_selected_practice_can_explicitly_open_a_new_table(
        tmp_path, other_unfinished, reason):
    with server(tmp_path / 'hands.sqlite3', waiting=True) as (address, handler, store):
        _, initial, cookie = call(address, '/api/state')
        cookie = cookie.split(';')[0]
        sid = cookie.partition('=')[2]
        assert call(address, '/api/start', cookie, {})[0] == 200
        table = handler.sessions[sid]
        document = table.env.recorder.document()
        metadata = deepcopy(table.env.recorder.metadata)
        player_id = metadata['players'][0]['player_id']
        if reason == 'before_rules_versions':
            del document['rules_version']
        else:
            document['final_hash'] = 'other result'
        store.save(document, metadata)
        original = store.player_records(player_id, hand_id=document['hand_id'])[0]
        handler.sessions.clear()
        handler.session_seen.clear()

        status, error, _ = call(address, '/api/state', cookie)
        assert status == 400 and error['code'] == 'practice_recovery_blocked'
        assert call(address, '/api/start', cookie, {})[0] == 400
        status, history, _ = call(address, '/api/sessions', cookie)
        assert status == 200 and history['sessions'][0]['id'] == initial['session_id']
        assert history['sessions'][0]['has_recovery']
        assert not history['sessions'][0]['resumable']
        status, home, _ = call(address, '/api/home', cookie)
        assert status == 200 and home['can_start_practice'] and home['practice'] is None

        if other_unfinished:
            other = WebTable(seed=11, record_store=store, player_id=player_id)
            status, error, _ = call(address, '/api/new', cookie, {})
            assert status == 400 and '尚未打完' in error['error']
            assert call(address, '/api/practice', cookie, {})[0] == 400
            assert len(stored_hands(store.path)) == 2
            finish(other)

        status, current, _ = call(address, '/api/practice', cookie, {})
        assert status == 200 and current['waiting']
        assert current['session_id'] != initial['session_id']
        assert current['totals'] == [1000] * 4
        assert call(address, '/api/start', cookie, {})[0] == 200
        assert store.player_records(player_id, hand_id=document['hand_id'])[0] == original
        assert len(stored_hands(store.path)) == 2 + other_unfinished


def test_second_tab_cannot_repeat_a_move_after_the_table_advances(tmp_path):
    path = tmp_path / 'hands.sqlite3'
    with server(path) as (address, handler, store):
        _, before, cookie = call(address, '/api/state')
        cookie = cookie.split(';')[0]
        sid = cookie.partition('=')[2]
        stale = {'X-Mahjong16-Decision': before['decision_token']}
        discard = next(a for a in before['legal_actions'] if a['type'] == 'DISCARD')
        status, after, _ = call(address, '/api/action', cookie, discard, stale)
        assert status == 200 and after['decision_token'] != before['decision_token']
        # The second tab offers a move that happens to be legal again on the advanced table.
        saved = private_state(handler.sessions[sid].env)
        move = after['legal_actions'][0]
        status, error, _ = call(address, '/api/action', cookie, move, stale)
        assert status == 400 and '其他分頁' in error['error']
        assert private_state(handler.sessions[sid].env) == saved
    # Restoring the table keeps an open tab usable.
    with server(path) as (address, handler, store):
        cookie = f'mahjong16_{address[1]}={sid}'
        assert call(address, '/api/action', cookie, move,
                    {'X-Mahjong16-Decision': after['decision_token']})[0] == 200


def test_decision_token_does_not_reveal_other_answers_in_a_reaction_window(tmp_path):
    store = HandStore(tmp_path / 'hands.sqlite3')
    try:
        for seed in range(20):
            table = WebTable(seed, record_store=store, player_id='player',
                             human_pids={0, 1, 2, 3})
            while not table.env.done:
                if table.env.phase == 'REACTION' and len(table.env.pending_reactions()) > 1:
                    token = table.decision_token()
                    other = table.env.pending_reactions()[-1]
                    table.apply({'type': 'PASS'}, pid=other)
                    assert table.env.phase == 'REACTION'
                    assert table.decision_token() == token
                    return
                actor = table.actor()
                table.apply(table.bot.choose(table.env._obs(actor)), pid=actor)
        pytest.fail('no shared reaction window was reached')
    finally:
        store.close()


def test_clock_moved_back_does_not_make_an_older_hand_the_latest(tmp_path, monkeypatch):
    times = iter(f'2026-01-01T00:{minute:02}:00+00:00' for minute in range(59, 0, -1))
    monkeypatch.setattr('app.web._now', lambda: next(times))
    store = HandStore(tmp_path / 'hands.sqlite3')
    try:
        table = WebTable(7, record_store=store, player_id='player')
        finish(table)
        table.next_hand()
        latest = table.env.recorder.records[-1]['hand_id']
        assert store.latest_hand_id(table.table_id) == latest
        assert [head['hand_id'] for head in store.session_hands('player', heads=True)] == [latest]
        hands = store.session_hands('player', table_id=table.table_id)
        assert [hand['round'] for hand in hands] == [1, 2]
    finally:
        store.close()
