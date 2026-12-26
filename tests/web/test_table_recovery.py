"""Restore committed engine prefixes, including RNG and exactly-once settlement."""
from copy import deepcopy
import json

import pytest

from app.hand_store import HandStore, stored_hand
from app.web import WebTable
from domain.gameplay.recording import private_state, replay_hand
from domain.scoring.lookup import load_scoring_assets
from domain.tiles import flower_ids
from tests.helpers.tile_pool import dealt_wall


def document(store, table):
    return stored_hand(store.path, table.env.recorder.records[-1]['hand_id'])


def play_step(table):
    pid = table.actor()
    table.apply(table.bot.choose(table.env._obs(pid)), pid=pid, source='bot')
    if table.env.done:
        table.settle()


def test_restart_restores_reaction_and_future_hands(tmp_path):
    path = tmp_path / 'hands.sqlite3'
    with_store = HandStore(path)
    table = WebTable(7, human_pids={0, 1, 2, 3}, record_store=with_store)
    # Stop immediately after a discard opens a simultaneous reaction window.
    while table.env.phase != 'REACTION':
        play_step(table)
    original = document(with_store, table)
    before = private_state(table.env)
    with_store.close()
    store = HandStore(path)
    try:
        restored = WebTable.restore(document(store, table), store)
        assert private_state(restored.env) == before
        assert restored.table_id == table.table_id
        while not restored.env.done:
            play_step(restored)
        replay_hand(document(store, restored))
        # Continue the uninterrupted branch independently and compare outcome and next deal.
        table.env.recorder = None
        table.recording_enabled = False
        while not table.env.done:
            play_step(table)
        assert restored.totals == table.totals
        totals = list(restored.totals)
        finished = document(store, restored)
        resumed_finished = WebTable.restore(finished, store)
        resumed_finished.settle()
        assert resumed_finished.totals == totals
        for candidate in (table, restored, resumed_finished):
            candidate.human_pids = {0, 1, 2, 3}
            candidate.start_hand()
        assert private_state(table.env) == private_state(restored.env)
        assert private_state(restored.env) == private_state(resumed_finished.env)
        assert restored.env.wall != original['setup']['wall']
        assert resumed_finished.round == 2
        replay_hand(document(store, resumed_finished))
    finally:
        store.close()


@pytest.mark.parametrize('when', ['next_hand', 'opening_win', 'mid_hand'])
def test_resumed_scoring_uses_the_table_captured_at_each_deal(tmp_path, monkeypatch, when):
    store = HandStore(tmp_path / 'hands.sqlite3')
    try:
        if when == 'mid_hand':
            table = WebTable(7, human_pids=set(range(4)), record_store=store)
            play_step(table)
            assert not table.env.done
        else:
            table = WebTable(123, human_pids=set(), record_store=store)
            assert table.env.done
        saved = document(store, table)
        before = list(table.totals)
        original = saved['scoring']['values']
        updated = {key: value + (key != 'dealer') for key, value in original.items()}
        path = tmp_path / 'updated.json'
        path.write_text(json.dumps(updated), encoding='utf-8')
        monkeypatch.setenv('MAHJONG16_SCORING_JSON', str(path))
        load_scoring_assets.cache_clear()

        restored = WebTable.restore(saved, store)
        assert restored.totals == before
        if when == 'mid_hand':
            while not restored.env.done:
                play_step(restored)
        else:
            if when == 'opening_win':
                wall = dealt_wall({0: [*flower_ids(), *range(8)]}, [8], flowers=True)
                monkeypatch.setattr('domain.table.deal.full_wall', lambda *_: list(wall))
            restored.start_hand()

        finished = document(store, restored)
        if when == 'opening_win':
            assert finished['steps'] == []
            assert finished['settlement']['flower_win_type'] == 'ba_xian'
        assert finished['scoring']['values'] == (original if when == 'mid_hand' else updated)
        payments = finished['settlement']['payments']
        assert any(payments)
        assert finished['metadata']['settlement']['payments'] == payments
        expected = [total + delta for total, delta in zip(before, payments)]
        assert finished['metadata']['totals_after'] == restored.totals == expected
        replay_hand(finished)
        resumed = WebTable.restore(finished, store)
        resumed.settle()
        assert resumed.totals == expected
    finally:
        load_scoring_assets.cache_clear()
        store.close()


def test_hands_saved_before_the_dice_resume_and_the_next_hand_rolls(tmp_path):
    store = HandStore(tmp_path / 'hands.sqlite3')
    try:
        table = WebTable(7, human_pids={0, 1, 2, 3}, record_store=store)
        saved = document(store, table)
        del saved['setup']['dice']
        del saved['metadata']['recovery']['manager']['dice']
        restored = WebTable.restore(saved, store)
        state = restored.snapshot()
        assert (state['dice'], state['opener']) == (None, table.env.opener_pid)
        while not restored.env.done:
            play_step(restored)
        restored.start_hand()
        assert len(restored.snapshot()['dice']) == 3
    finally:
        store.close()


def test_restore_rejects_incompatible_or_corrupt_records(tmp_path):
    store = HandStore(tmp_path / 'hands.sqlite3')
    try:
        table = WebTable(7, record_store=store)
        original = document(store, table)
        for field in ('rules_version', 'final_hash'):
            broken = deepcopy(original)
            broken[field] = 'wrong'
            with pytest.raises(ValueError):
                WebTable.restore(broken, store)
        old = deepcopy(original)
        old['metadata'].pop('recovery')
        with pytest.raises(ValueError, match='續局資訊'):
            WebTable.restore(old, store)
    finally:
        store.close()


def test_hand_from_another_build_resumes_unless_its_replay_differs(tmp_path):
    from app.web_records import can_resume, session_summary

    path = tmp_path / 'hands.sqlite3'
    store = HandStore(path)

    def status():
        head, = store.session_hands(player_id, heads=True)
        summary = session_summary(head)
        record, = store.player_records(player_id)
        assert can_resume(record, store, player_id) == summary['resumable']
        return record, summary['resumable'], summary['incompatible']

    try:
        table = WebTable(7, record_store=store)
        player_id = table.record_players[0]['player_id']
        saved = {**table.env.recorder.document(), 'engine_version': 'another build'}
        store.save(saved, table.env.recorder.metadata)
        record, *state = status()
        assert state == [True, False]
        restored = WebTable.restore(record, store)
        restored.act(restored.env.legal_actions(0)[0])
        assert status()[1]

        store.save({**saved, 'final_hash': 'other result'}, table.env.recorder.metadata)
        record, *state = status()
        assert state == [True, False]
        with pytest.raises(ValueError, match='不符'):
            WebTable.restore(record, store)
        assert status()[1:] == (False, True)
        assert status()[0] == record
    finally:
        store.close()
    store = HandStore(path)  # A corrected build gets another chance to verify the hand.
    try:
        assert status()[1:] == (True, False)
    finally:
        store.close()


def test_snapshot_uses_current_hand_jang_and_replay_player_control(tmp_path):
    """Settlement must not display the next hand's jang on the table just finished."""
    from app.web_records import replay_frames

    store = HandStore(tmp_path / 'hud.sqlite3')
    try:
        table = WebTable(7, record_store=store)
        table.hand_manager_state['jang_count'] = 2
        table.manager.state.jang_count = 3
        snapshot = table.snapshot()
        assert snapshot['jang_count'] == 2
        while not table.env.done:
            table.act(table.bot.choose(table.env._obs(0)))
        recorded = document(store, table)
        player_id = table.record_players[0]['player_id']
        frames = replay_frames(recorded, player_id, viewer=1)
        assert {frame['state']['jang_count'] for frame in frames} == {2}
        assert frames[0]['state']['replay_humans'] == [False, False, False, True]
        del recorded['metadata']['recovery']
        assert replay_frames(recorded, player_id)[0]['state']['jang_count'] is None
    finally:
        store.close()


@pytest.mark.parametrize('case', ['settled', 'unfinished', 'restart'])
def test_expired_room_cannot_resume_after_restart(tmp_path, monkeypatch, case):
    import threading

    from app.web_records import can_resume, replay_frames, session_summary
    from app.web_rooms import RoomRegistry

    path = tmp_path / 'hands.sqlite3'
    store = HandStore(path)
    registry = RoomRegistry()
    try:
        def make_table(**kwargs):
            return WebTable(7, record_store=store, defer_recording=True, **kwargs)

        room = registry.create('host', make_table, player_id='player')
        with room.changed:
            room.start('host')
            if case != 'unfinished':
                while not room.table.env.done:
                    pid = room.table.actor()
                    action = room.table.bot.choose(room.table.env._obs(pid))
                    room.apply(action, pid=pid, source='bot')
        saved, = store.player_records('player')
        assert can_resume(saved, store, 'player')
        if case != 'restart':
            stop = threading.Event()
            ticks = iter([False, True])
            monkeypatch.setattr(stop, 'wait', lambda _: next(ticks))
            monkeypatch.setattr('app.web_rooms.time.monotonic', lambda: room.last_active + 3601)
            registry.run(stop)
            assert room.code not in registry.rooms
    finally:
        store.close()

    store = HandStore(path)
    try:
        record, = store.player_records('player')
        head, = store.session_hands('player', heads=True)
        summary = session_summary(head)
        assert head['current_participant']
        assert can_resume(record, store, 'player') == (case == 'restart')
        assert summary['resumable'] == (case == 'restart')

        def restore(doc):
            return WebTable.restore(doc, store)

        restarted = RoomRegistry()
        if case == 'restart':
            recovered = restarted.recover('host', 'player', saved, restore, store=store)
            assert recovered.table.totals == room.table.totals
        else:
            assert record['interruption_reason'] == 'room_expired'
            with pytest.raises(ValueError, match='重新開啟紀錄'):
                restarted.recover('host', 'player', saved, restore, store=store)

        if case == 'unfinished':
            assert record['storage_status'] == 'interrupted'
            assert summary['completed_hands'] == 0
        else:
            assert record['storage_status'] == 'completed'
            assert summary['completed_hands'] == 1
            assert summary['totals'] == room.table.totals
            assert record['settlement'] == saved['settlement']
            final = replay_frames(record, 'player')[-1]['state']
            assert final['settlement']['payments'] == saved['settlement']['payments']
    finally:
        store.close()


@pytest.mark.parametrize('advanced', [False, True], ids=['four-humans', 'advanced-ai-seat'])
def test_restart_between_forced_passes_never_stalls_an_online_table(tmp_path, advanced):
    import time

    from app.web_rooms import RoomRegistry
    from tests.web.test_seat_ai import Decisions

    forced = [{'type': 'PASS'}]
    members = ['host', 'seat1', 'seat2', 'seat3']
    cuts = []  # (saved database, state once every forced pass is in)

    def forced_seats(env):
        return [pid for pid in env.pending_reactions() if env.legal_actions(pid) == forced]

    def capture(store, room, batch, name):
        """Copy the database whenever a commit leaves forced passes unanswered."""
        save = store.save

        def save_and_copy(document, metadata):
            save(document, metadata)
            if forced_seats(room.table.env):
                batch.append(tmp_path / f'{name}-{len(batch)}.sqlite3')
                store.backup(batch[-1])

        store.save = save_and_copy

    store = HandStore(tmp_path / 'hands.sqlite3')
    registry = RoomRegistry()
    try:
        room = registry.create('host', lambda **kwargs: WebTable(
            7, record_store=store, defer_recording=True, ai_service=Decisions(), **kwargs),
            player_id='host')
        for member in members[1:]:
            registry.join(member, room.code, player_id=member)
        if advanced:
            registry.leave('seat1')
        with room.changed:
            if advanced:
                room.set_ai_levels('host', ['standard', 'advanced', 'standard', 'standard'])
            room.start('host')
            # Keep one window of forced passes only, and one that also holds a real choice.
            wanted = [False, True]
            while wanted:
                assert not room.table.env.done
                batch = []
                capture(store, room, batch, f'cut{len(wanted)}')
                while not batch and not room.table.env.done:
                    pid = room.table.actor()
                    room.apply(room.table.bot.choose(room.table.env._obs(pid)), pid=pid)
                del store.save
                choosers = room.table.env.pending_reactions()
                if (1 in choosers if advanced else bool(choosers)) == wanted[0]:
                    cuts += [(path, private_state(room.table.env)) for path in batch]
                    wanted.pop(0)
                else:
                    for path in batch:
                        path.unlink()
                # Answer the remaining real choices before the next discard.
                while room.table.env.phase == 'REACTION':
                    pid = room.table.actor()
                    room.apply(forced[0], pid=pid)
    finally:
        store.close()

    with_choice = 0
    first_cuts = len(cuts)
    for path, expected in cuts:  # Grows while a resumed table is interrupted again.
        store = HandStore(path)
        service = Decisions()
        registry = RoomRegistry()
        try:
            for member in members:
                if advanced and member == 'seat1':
                    continue
                saved, = store.player_records(member)
                room = registry.recover(member, member, saved, lambda doc: WebTable.restore(
                    doc, store, ai_service=service), store=store)
            env = room.table.env
            before = {pid: env.legal_actions(pid) for pid in env.pending_reactions()}
            assert forced_seats(env)
            again = []
            capture(store, room, again, path.stem)
            with room.changed:
                now = time.monotonic()
                room.seen = dict.fromkeys(room.seen, now)
                room.tick(now)
                assert private_state(env) == expected
                cuts += [(copy, expected) for copy in again]
                choices = {pid: actions for pid, actions in before.items() if actions != forced}
                assert {pid: env.legal_actions(pid) for pid in env.pending_reactions()} == choices
                assert not service.jobs
                recorded = document(store, room.table)
                assert private_state(replay_hand(recorded)) == expected
                assert {item['source'] for item in recorded['metadata']['decisions'][-len(
                    before.keys() - choices.keys()):]} == {'auto_pass'}
                if choices:
                    with_choice += 1
                    room.tick(now + 1)
                    assert private_state(env) == expected
                    # Only the bot seat's own choice starts a search, and nothing cancels it.
                    assert len(service.jobs) == int(advanced)
                    room.tick(now + 2)
                    assert not any(job.cancelled.is_set() for _, job in service.jobs)
        finally:
            store.close()
    assert len(cuts) > first_cuts and 0 < with_choice < len(cuts)


def test_expired_room_policy_does_not_interrupt_completed_practice(tmp_path):
    from app.web_records import can_resume

    store = HandStore(tmp_path / 'hands.sqlite3')
    try:
        table = WebTable(7, record_store=store, player_id='player')
        while not table.env.done:
            table.act(table.bot.choose(table.env._obs(0)))
        table.interrupt_recording('session_expired')
        record = document(store, table)
        assert record['storage_status'] == 'completed'
        assert record['interruption_reason'] is None
        assert can_resume(record, store, 'player')
    finally:
        store.close()
