"""Local browser table backed by the existing Taiwan Mahjong rules engine."""
from __future__ import annotations

import argparse
import base64
import hmac
from contextlib import nullcontext, suppress
from copy import deepcopy
from dataclasses import asdict
import html
from io import BytesIO
import json
import logging
import math
import re
import secrets
import signal
import socket
import sqlite3
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import SplitResult, parse_qs, parse_qsl, unquote, urlencode, urlsplit
from uuid import uuid4

import mahjong16_engine

from app.web_ai import AdvancedAI, load_advanced_ai
from app.episode import observation as bot_observation
from app.web_public import PublicError, PublicRooms, source_ip
from app.web_rooms import RoomRegistry, WebRoom, legal_match, player_name
from app.web_view import hide_seats
from app.hand_store import HandStore, PersistentHandRecorder, RecordingError, _now
from app.ai_history import ADVANCED_STRATEGY, public_ai_failure

from domain.gameplay.game_env import Mahjong16Env
from domain.gameplay.recording import replay_hand
from domain.rules.ruleset import Ruleset
from bots.greedy import GreedyBotStrategy
from app.table import TableManager, TableState
from domain.scoring.engine import compute_payments, score_with_breakdown
from domain.scoring.lookup import load_scoring_assets
from domain.scoring.score_types import ScoringContext, ScoringTable

WEB_ROOT = Path(__file__).resolve().parents[1] / 'ui' / 'web'
MAX_PASSCODE_FAILURES = 5
PASSCODE_WAIT_SECONDS = 30
MAX_LOGIN_TARGET = 1024


def login_target(requested: str) -> str:
    """Return the table page to open after signing in, or the home page.

    Only the query of the root page survives, re-encoded behind a fixed '/?', so the result can
    never name another site or add a response header.
    """
    try:
        url = urlsplit(requested)
        query = parse_qsl(url.query) if len(requested) <= MAX_LOGIN_TARGET else []
    except ValueError:
        return '/'
    if url.scheme or url.netloc or url.path != '/' or not query:
        return '/'
    return '/?' + urlencode(query)


class PracticeRecoveryBlocked(ValueError):
    """The selected practice table cannot be restored from its saved head."""

    def __init__(self) -> None:
        super().__init__('原對局與目前版本不相容，請先查看牌局紀錄。')


class WebTable:
    """Engine-backed table with private viewer snapshots and legal human actions."""

    def __init__(self, seed: int | None = None, human_pids: set[int] | None = None, *,
                 record_store: HandStore | None = None, defer_recording: bool = False,
                 player_id: str | None = None, waiting: bool = False,
                 ai_service: AdvancedAI | None = None):
        self.human_pids = {0} if human_pids is None else set(human_pids)
        self.auto_ting_discard = [True] * 4
        self.ai_service = ai_service
        self.ai_levels = ['standard'] * 4
        self.next_ai_levels = None
        self.ai_failures = [None] * 4
        self.ai_pending = None
        self.decision_version = 0
        self.public_moves: int | None = None
        self.waiting = waiting
        self.record_store = record_store
        self.recording_enabled = record_store is not None and not defer_recording
        self.recording_error = False
        self.table_id = str(uuid4())
        self.record_players = [
            {'player_id': str(uuid4()) if pid in self.human_pids else None,
             'name': '玩家' if pid in self.human_pids else '電腦玩家',
             'human': pid in self.human_pids} for pid in range(4)
        ]
        if player_id and 0 in self.human_pids:
            self.record_players[0]['player_id'] = player_id
        self.record_source = 'practice'
        self.env = Mahjong16Env(Ruleset(randomize_seating_and_dealer=False), seed=seed)
        self.bot = GreedyBotStrategy()
        self.events: list[dict] = []
        self.room_checkpoint = None
        self.request_id = None
        self.lock = threading.Lock()
        self.scoring = load_scoring_assets(
            self.env.rules.scoring_profile, self.env.rules.scoring_overrides_path
        )
        self.new_table(waiting=waiting)

    def new_table(self, *, activate_recording: bool = False, waiting: bool = False,
                  reset_ai: bool = True) -> None:
        """Start a table with 1,000 points each; seats are drawn when its first hand starts."""
        self.check_recording()
        if self.recording_enabled and getattr(self, 'round', 0) and not self.env.done:
            raise ValueError('本局尚未結束，請先胡牌或流局後再開新對局。')
        self.cancel_ai()
        if reset_ai:
            self.ai_levels = ['standard'] * 4
        elif self.next_ai_levels is not None:
            self.ai_levels = self.next_ai_levels
        self.next_ai_levels = None
        self.ai_failures = [None] * 4
        self.waiting = waiting
        self.table_id = str(uuid4())
        if activate_recording:
            self.recording_enabled = self.record_store is not None
        self.manager = TableManager(self.env.rules, seed=self.env.reset_rng_seed)
        self.totals = [1000] * self.env.rules.n_players
        self.round = 0
        if waiting:
            # The unrecorded placeholder is never exposed or used as the first deal.
            self.hand_manager_state = asdict(self.manager.state)
            self.settlement = None
            self.events = []
            self.env.recorder = None
            self.env.reset()
        else:
            self.start_hand()

    def start_hand(self, playback: list | None = None) -> None:
        """Deal the next hand using the shared dealer and round-wind manager."""
        self.check_recording()
        self.cancel_ai()
        self.waiting = False
        if self.next_ai_levels is not None:
            self.ai_levels = self.next_ai_levels
            self.next_ai_levels = None
        self.ai_failures = [None] * 4
        self.round += 1
        self.events = []
        self.settlement = None
        if not self.manager.state.seat_winds:
            self.manager.initialize(self.env.rules.n_players)
        self.hand_manager_state = asdict(self.manager.state)
        self.hand_manager_rng = self.manager.rng.getstate()
        if self.recording_enabled:
            metadata = {
                'table_id': self.table_id, 'hand_index': self.round,
                'started_at': _now(), 'source': self.record_source,
                'totals_before': list(self.totals),
                'players': deepcopy(self.record_players), 'seat_events': [], 'decisions': [],
                'ai_levels': list(self.ai_levels), 'ai_failures': [],
            }
            self.env.recorder = PersistentHandRecorder(
                self.record_store, metadata, recovery=self.recovery_state)
        try:
            self.manager.start_hand(self.env)
        except RecordingError:
            self.recording_error = True
            raise
        # A restored table may carry the previous hand's scoring until the new deal.
        if isinstance(self.env.recorder, PersistentHandRecorder):
            self.scoring = ScoringTable(**self.env.recorder.records[-1]['scoring'])
        self.advance(playback)

    def recovery_state(self) -> dict:
        """Save the table contract with each committed engine prefix, without credentials."""
        recovery = {
            'version': 1, 'manager': deepcopy(self.hand_manager_state),
            'manager_rng': self.hand_manager_rng, 'env_rng': self.env.rng.getstate(),
            'human_pids': sorted(self.human_pids),
            'auto_ting_discard': list(self.auto_ting_discard),
            'ai_levels': list(self.ai_levels), 'ai_failures': list(self.ai_failures),
            'next_ai_levels': self.next_ai_levels,
            'players': deepcopy(self.record_players),
        }
        if self.room_checkpoint is not None:
            recovery['room'] = self.room_checkpoint()
        return recovery

    @classmethod
    def restore(cls, document: dict, store: HandStore, *,
                ai_service: AdvancedAI | None = None) -> WebTable:
        """Verify a durable prefix before restoring it; never reapply settled payments.

        A hand that replays to another result is refused until the server restarts, so its
        player can still open a new table.
        """
        metadata = deepcopy(document['metadata'])
        recovery = metadata.get('recovery', {})
        if recovery.get('version') != 1:
            raise ValueError('這份舊牌譜不含續局資訊，只能查看紀錄。')
        try:
            env = replay_hand(document)
        except ValueError as error:
            store.failed_replays.add(document['hand_id'])
            raise ValueError('重新核對這局的結果與紀錄不符，無法續局。') from error
        # Replay uses a fixed-wall subclass; resumed future hands must shuffle normally.
        env.__class__ = Mahjong16Env
        env.reset_rng_seed = document['seed']
        table = cls(human_pids=set(recovery['human_pids']), defer_recording=True,
                    ai_service=ai_service)
        table.env = env
        table.scoring = ScoringTable(**document['scoring'])
        table.manager = TableManager(env.rules)
        table.manager.state = TableState(**recovery['manager'])
        table.hand_manager_state = recovery['manager']
        table.hand_manager_rng = recovery['manager_rng']

        def tuples(value):
            return tuple(tuples(item) for item in value) if isinstance(value, list) else value

        env.rng.setstate(tuples(recovery['env_rng']))
        table.manager.rng.setstate(tuples(recovery['manager_rng']))
        table.record_store = store
        table.recording_enabled = True
        table.record_players = recovery['players']
        table.record_source = metadata['source']
        table.table_id = metadata['table_id']
        table.round = metadata['hand_index']
        table.auto_ting_discard = recovery['auto_ting_discard']
        table.ai_levels = recovery.get('ai_levels', ['standard'] * 4)
        table.next_ai_levels = recovery.get('next_ai_levels')
        table.ai_failures = recovery.get('ai_failures', [None] * 4)
        table.totals = list(metadata['totals_before'])
        table.settlement = None
        if env.done:
            settlement = metadata.get('settlement')
            expected = [a + b for a, b in zip(table.totals, document['settlement']['payments'])]
            if (not settlement or metadata.get('totals_after') != expected or
                    settlement['payments'] != document['settlement']['payments']):
                store.failed_replays.add(document['hand_id'])
                raise ValueError('牌桌結算紀錄不一致，無法續局。')
            table.totals = expected
            table.settlement = settlement
            table.manager.finish_hand(env)
        recorder = PersistentHandRecorder(store, metadata, recovery=table.recovery_state)
        recorder.records = [{key: deepcopy(value) for key, value in document.items()
                             if key not in ('metadata', 'storage_status', 'interruption_reason')}]
        recorder._table = table.scoring
        # Window numbers are monotonically assigned when a turn opens reactions.
        windows = [step['window'] for step in document['steps'] if step['window'] is not None]
        recorder._window = max(windows, default=0)
        if env.phase == 'REACTION' and (not document['steps'] or
                                       document['steps'][-1]['phase'] != 'REACTION'):
            recorder._window += 1
        env.recorder = recorder
        return table

    def check_recording(self) -> None:
        """Keep failed tables stopped, without blocking other rooms or hiding the error."""
        if self.recording_error:
            raise RecordingError('牌譜保存失敗，本桌已暫停；請聯絡管理者。')

    def interrupt_recording(self, reason: str) -> None:
        """Retain a durable prefix when a table is discarded or replaced."""
        self.cancel_ai()
        recorder = self.env.recorder
        if isinstance(recorder, PersistentHandRecorder) and recorder.records:
            try:
                self.record_store.interrupt(recorder.records[-1]['hand_id'], reason)
            except (OSError, sqlite3.Error) as error:
                self.recording_error = True
                raise RecordingError('牌譜保存失敗，本桌已暫停；請聯絡管理者。') from error

    def record_seat(self, pid: int, player: dict) -> None:
        """Record pseudonymous seat ownership changes without storing session credentials."""
        if self.record_players[pid] == player:
            return
        self.record_players[pid] = deepcopy(player)
        recorder = self.env.recorder
        if isinstance(recorder, PersistentHandRecorder):
            recorder.metadata['seat_events'].append({
                'after_seq': len(recorder.records[-1]['steps']),
                'at': _now(), 'pid': pid, **deepcopy(player),
            })
            try:
                recorder.persist()
            except RecordingError:
                self.recording_error = True
                raise

    def cancel_ai(self) -> None:
        """Invalidate outstanding work before a move, takeover, hand or table change."""
        self.decision_version += 1
        if self.ai_pending is not None:
            self.ai_pending[2].cancel()
            self.ai_pending = None

    def set_ai_levels(self, levels: list[str]) -> None:
        """Save preferences now; active searches and the current hand keep their original levels."""
        self.check_recording()
        if (not isinstance(levels, list) or len(levels) != 4 or
                any(level not in ('standard', 'advanced') for level in levels)):
            raise ValueError('請為四個座位選擇標準或進階 AI。')
        if not self.waiting and not self.env.done:
            self.next_ai_levels = list(levels) if levels != self.ai_levels else None
        else:
            self.ai_levels = list(levels)
            self.next_ai_levels = None
        self.persist_settings()

    def persist_settings(self) -> None:
        """Commit between-hand preferences to the existing durable table head."""
        if isinstance(self.env.recorder, PersistentHandRecorder):
            try:
                self.env.recorder.persist()
            except RecordingError:
                self.recording_error = True
                raise

    def choose_bot(self, pid: int) -> dict | None:
        """Poll a versioned search; only this table's caller can commit its result."""
        if self.ai_levels[pid] == 'standard' or self.ai_failures[pid]:
            return self.bot.choose(bot_observation(self.env, pid))
        key = (self.table_id, self.round, self.decision_version, pid)
        if self.ai_pending is not None:
            pending_key, _, search = self.ai_pending
            if pending_key != key:
                self.cancel_ai()
                key = (self.table_id, self.round, self.decision_version, pid)
            elif search.expired():
                self.cancel_ai()
                self.fail_ai(pid, 'TimeoutError')
                return self.bot.choose(bot_observation(self.env, pid))
            elif not search.future.done():
                return None
            else:
                self.ai_pending = None
                try:
                    action = search.future.result()
                    if action not in self.env.legal_actions(pid):
                        raise ValueError('Illegal advanced AI action')
                    return action
                except Exception as error:
                    logging.exception('Advanced seat decision failed')
                    self.fail_ai(pid, type(error).__name__)
                    return self.bot.choose(bot_observation(self.env, pid))
        if self.ai_service is None:
            self.fail_ai(pid, 'unavailable')
        else:
            search = self.ai_service.submit(bot_observation(self.env, pid))
            if search is not None:
                self.ai_pending = (key, pid, search)
                return None
            self.fail_ai(pid, 'capacity')
        return self.bot.choose(bot_observation(self.env, pid))

    def fail_ai(self, pid: int, reason: str) -> None:
        """Keep a seat on Greedy for this hand; retain private diagnostics in records."""
        self.ai_failures[pid] = reason
        logging.warning('Advanced AI fallback table=%s hand=%s seat=%s reason=%s',
                        self.table_id, self.round, pid, reason)
        recorder = self.env.recorder
        if isinstance(recorder, PersistentHandRecorder):
            recorder.metadata.setdefault('ai_failures', []).append({
                'pid': pid, 'reason': reason, 'after_seq': len(recorder.records[-1]['steps']),
                'at': _now(),
            })
            self.persist_settings()

    def next_hand(self) -> dict:
        """Continue a completed hand without clearing accumulated points."""
        if not self.env.done:
            raise ValueError('本局尚未結束。')
        playback = []
        self.start_hand(playback)
        return {**self.snapshot(), 'playback': playback}

    def settle(self) -> None:
        """Settle a finished hand exactly once, before advancing dealer state."""
        if not self.env.done or self.settlement is not None:
            return
        ctx = ScoringContext.from_env(self.env, self.scoring)
        rewards, breakdown = score_with_breakdown(ctx)
        payments, _ = compute_payments(
            ctx, self.env.rules.base_points, self.env.rules.tai_points,
            rewards=rewards, breakdown=breakdown,
        )
        self.totals = [total + delta for total, delta in zip(self.totals, payments)]
        self.settlement = {
            'tai': rewards[self.env.winner] if self.env.winner is not None else 0,
            'breakdown': breakdown.get(self.env.winner, []),
            'payments': payments, 'base_points': self.env.rules.base_points,
            'tai_points': self.env.rules.tai_points, 'tai_cap': self.env.rules.tai_cap,
            'payer': self.env.turn_at_win if self.env.win_source == 'RON' else None,
            'flower_win_type': self.env.flower_win_type,
        }
        if isinstance(self.env.recorder, PersistentHandRecorder):
            self.env.recorder.metadata.update({
                'totals_after': list(self.totals), 'settlement': deepcopy(self.settlement),
            })
            try:
                self.env.recorder.persist()
            except RecordingError:
                self.recording_error = True
                raise
        self.manager.finish_hand(self.env)

    def actor(self) -> int:
        """Return the turn actor or first unanswered seat for sequential clients."""
        return self.env.actor()

    def apply(
        self, action: dict, playback: list | None = None, pid: int | None = None,
        *, source: str = 'human',
    ) -> None:
        """Apply and record an already validated action."""
        self.check_recording()
        pid, phase = self.actor() if pid is None else pid, self.env.phase
        self.cancel_ai()
        if isinstance(self.env.recorder, PersistentHandRecorder):
            self.env.recorder.step_context = {
                'pid': pid, 'source': source,
                'player_id': self.record_players[pid]['player_id'],
            }
            if source == 'bot':
                self.env.recorder.step_context.update(
                    strategy=(ADVANCED_STRATEGY if self.ai_levels[pid] == 'advanced'
                              and not self.ai_failures[pid] else 'greedy'),
                    ai_failure=self.ai_failures[pid])
            if self.request_id is not None:
                self.env.recorder.step_context['request_id'] = self.request_id
        try:
            _, _, _, info = self.env.step(action, pid=pid)
        except RecordingError:
            self.recording_error = True
            raise
        # Bot searches and pending replies do not change the player's decision window.
        if self.public_moves is not None and (phase != 'REACTION' or self.env.phase != 'REACTION'):
            self.public_moves += 1
        resolved = info.get('resolved_claim')
        # Tentative or rejected claims can contain tiles still hidden in a player's hand.
        if resolved:
            self.events.append(deepcopy(resolved))
        elif phase == 'TURN':
            self.events.append({'pid': pid, **deepcopy(action)})
        self.events = self.events[-60:]
        if resolved:
            self.record_frame(playback, resolved['pid'], resolved['type'])
        elif phase == 'TURN':
            self.record_frame(playback, pid, action['type'])

    def record_frame(self, playback: list | None, pid: int, action_type: str) -> None:
        """Capture immutable public states for presentation, without further gameplay."""
        if playback is not None:
            state = deepcopy(self.snapshot())
            state['legal_actions'] = []
            state['ting_options'] = []
            playback.append({'state': state, 'pid': pid, 'type': action_type})

    def ting_discard(self) -> dict | None:
        """Return the forced drawn discard after ting, retaining any winning choice."""
        if self.env.done or self.env.phase != 'TURN':
            return None
        pid = self.actor()
        if not self.auto_ting_discard[pid]:
            return None
        actions = self.env.legal_actions(pid)
        if (self.env.players[pid].declared_ting and len(actions) == 1
                and actions[0]['type'] == 'DISCARD' and actions[0]['from'] == 'drawn'):
            return actions[0]
        return None

    def advance(
        self, playback: list | None = None, *, auto_discard_ting: bool = True
    ) -> None:
        """Play bots until a meaningful human choice or round end."""
        if self.waiting:
            return
        while not self.env.done:
            if self.env.phase == 'REACTION':
                # Bots and forced passes must not wait behind a human's decision.
                automatic = next((pid for pid in self.env.pending_reactions()
                                  if pid not in self.human_pids
                                  or self.env.legal_actions(pid) == [{'type': 'PASS'}]), None)
                if automatic is None:
                    return
                forced = self.env.legal_actions(automatic) == [{'type': 'PASS'}]
                action = {'type': 'PASS'} if forced else self.choose_bot(automatic)
                if action is None:
                    return
                self.apply(action, playback, pid=automatic,
                           source=('auto_pass' if self.env.legal_actions(automatic)
                                   == [{'type': 'PASS'}] else 'bot'))
                continue
            pid = self.actor()
            actions = self.env.legal_actions(pid)
            ting_discard = self.ting_discard() if auto_discard_ting else None
            if ting_discard is not None:
                self.apply(ting_discard, playback, source='auto_ting')
                continue
            if pid in self.human_pids:
                if actions == [{'type': 'PASS'}]:
                    self.apply(actions[0], playback, source='auto_pass')
                    continue
                return
            action = self.choose_bot(pid)
            if action is None:
                return
            if self.env.phase == 'TURN':
                self.record_frame(playback, pid, 'THINK')
            self.apply(action, playback, source='bot')
        if playback is not None and (not playback or not playback[-1]['state']['done']):
            self.record_frame(playback, self.env.winner or 0,
                              'HU' if self.env.winner is not None else 'DRAW_GAME')
        self.settle()

    def decision_token(self) -> str | None:
        """Identify the current turn or reaction window without revealing its progress."""
        if self.public_moves is not None:
            return f'{self.table_id}.{self.round}.{self.public_moves}'
        if not isinstance(self.env.recorder, PersistentHandRecorder):
            return None
        recorder = self.env.recorder
        record = recorder.records[-1]
        token = record['final_hash']
        if self.env.phase == 'REACTION':
            # Other seats may answer first; the token stays the same for the whole window.
            for step in reversed(record['steps']):
                if step['window'] != recorder._window:
                    break
                token = step['before_hash']
        return token[:16]

    def act(self, action: dict, token: str | None = None) -> dict:
        """Reject stale/forged moves before mutating game state."""
        if token is not None and token != self.decision_token():
            raise ValueError('牌局已在其他分頁更新，請重新選牌。')
        matched = (None if self.waiting or self.env.done
                   or (self.env.phase != 'REACTION' and self.actor() != 0)
                   else legal_match(action, self.env.legal_actions(0)))
        if matched is None:
            raise ValueError('這個操作已失效，請重新選牌。')
        playback = []
        self.apply(matched, playback, pid=0)
        self.advance(playback)
        return {**self.snapshot(), 'playback': playback}

    def snapshot(self, viewer: int = 0) -> dict:
        """Expose public table state and the selected player's own hand."""
        self.check_recording()
        env = self.env
        result = env._obs(viewer)
        live = result.pop('live_public')
        result.update({
            'auto_ting_discard': self.auto_ting_discard[viewer],
            'waiting': self.waiting,
            'decision_token': self.decision_token(),
            'seat_ids': list(range(4)),
            'ai_hand_levels': list(getattr(env.recorder, 'metadata', {}).get(
                'ai_levels', self.ai_levels)),
            'ai_levels': list(self.next_ai_levels or self.ai_levels),
            'ai_degraded': [bool(reason) for reason in self.ai_failures],
            'ai_failure_reasons': [public_ai_failure(reason) for reason in self.ai_failures],
            'ai_editable': True,
            'ai_pending': self.ai_pending is not None,
            'player_name': self.record_players[viewer]['name'],
            'legal_actions': (env.legal_actions(viewer)
                              if not env.done and (env.phase == 'REACTION'
                                                   or self.actor() == viewer) else []),
            'reaction_choice': (deepcopy(env.reaction_responses.get(viewer))
                                if env.phase == 'REACTION' else None),
            'reaction_actions': (env.reaction_actions(viewer)
                                 if env.phase == 'REACTION' else []),
            # Reaction eligibility is private; only normal turn actors are public.
            'actor': None if env.done or env.phase == 'REACTION' else self.actor(),
            'done': env.done,
            'winner': env.winner, 'win_source': env.win_source,
            'dealer': env.dealer_pid, 'opener': env.opener_pid,
            # Three dice, or null for a hand recorded without them. The opener counts their total
            # in stacks from the right end of their wall and opens it there
            # (without flowers, 18 runs one stack into the next wall).
            'dice': deepcopy(env.dice), 'events': deepcopy(self.events),
            'round': self.round, 'quan_feng': env.quan_feng,
            # Use the hand's starting manager state; settlement already advances the next hand.
            'jang_count': self.hand_manager_state.get('jang_count'),
            'seat_winds': list(env.seat_winds), 'seating_order': list(env.seating_order),
            'dealer_streak': env.dealer_streak, 'totals': list(self.totals),
            'settlement': self.settlement,
            'remaining': env.tiles_left(),
            'players': [{'count': len(p.hand) + int(p.drawn is not None),
                         'has_drawn': p.drawn is not None,
                         'flowers': list(p.flowers), 'melds': deepcopy(melds),
                         'ting': p.declared_ting}
                        for p, melds in zip(env.players, result['melds_all'])],
        })
        if self.recording_enabled:
            result['session_id'] = self.table_id
        # Playback must not reveal opponents' concealed kongs or declared waits.
        for event in result['events']:
            if event['pid'] != viewer:
                event.pop('waits', None)
                if event['type'] == 'ANGANG':
                    event.pop('tile', None)

        def wait_details(waits: list[int]) -> list[dict]:
            return [{'tile': tile, 'unseen': max(
                0, live[tile] - result['hand'].count(tile) - int(result['drawn'] == tile)
            )} for tile in waits]

        result['ting_options'] = [
            {'tile': a['tile'], 'from': a['from'], 'waits': wait_details(a['waits'])}
            for a in result['legal_actions'] if a['type'] == 'TING'
        ]
        ready = not env.done and (result['declared_ting'] or result['drawn'] is None)
        result['ting_waits'] = wait_details(
            mahjong16_engine.waits(result['hand'], result['melds'])) if ready else []
        if env.done:
            # Reveal complete player perspectives only after the hand has finished.
            result['final_hands'] = [
                {'hand': list(player.hand), 'drawn': player.drawn,
                 'melds': deepcopy(player.melds), 'flowers': list(player.flowers)}
                for pid, player in enumerate(env.players)
            ]
            result['win_tile'] = env.win_tile
        if env.done and env.winner is not None:
            winner = env.players[env.winner]
            if env.flower_win_type:
                result['winning_hand'] = sorted(winner.flowers)
                if env.win_tile is not None and env.win_tile not in winner.flowers:
                    result['winning_hand'].append(env.win_tile)
            else:
                result['winning_hand'] = sorted(winner.hand) + (
                    [env.win_tile] if env.win_tile is not None else [])
        if self.waiting:
            hide_seats(result)
            result.update(hand=[], drawn=None, flowers=[], melds=[], remaining=0, actor=None,
                          legal_actions=[], ting_options=[], ting_waits=[])
            result['melds_all'] = [[], [], [], []]
            result['rivers'] = [[], [], [], []]
            for player in result['players']:
                player.update(count=0, has_drawn=False, flowers=[], melds=[])
        return result


class WebHandler(SimpleHTTPRequestHandler):
    """Serve the web table, private practice tables and shared multiplayer rooms."""

    sessions: dict[str, WebTable | None] = {}
    session_seen: dict[str, float] = {}
    session_lock = threading.RLock()
    rooms = RoomRegistry()
    access_authorization = b''
    access_lock = threading.Lock()
    # shortcut: kept in memory and shared by all visitors, because proxies hide client addresses;
    # count per client once the server can trust an address passed on by the proxy.
    access_failures = 0
    access_blocked_until = 0.0
    trusted_identity_issuer = ''
    record_store: HandStore | None = None
    ai_service: AdvancedAI | None = None

    def __init__(self, request, client_address, server):
        # Cookies ignore ports: isolate local test servers from the user's live table.
        self.cookie_name = f'mahjong16_{server.server_port}'
        self.access_cookie = f'mahjong16_access_{server.server_port}'
        # shortcut: reads cookies set before the rename; drop once those have been reissued.
        self.legacy_cookies = {self.cookie_name: f'qinghe_{server.server_port}',
                               self.access_cookie: f'qinghe_access_{server.server_port}'}
        self.sid = ''
        self.new_identity = False
        super().__init__(request, client_address, server, directory=str(WEB_ROOT))

    def parse_request(self) -> bool:
        """Check access before dispatching any HTTP method or allocating a game."""
        if not super().parse_request():
            return False
        # A keep-alive connection may carry requests from different authenticated accounts.
        self.sid = ''
        self.new_identity = False
        self.player_id = None
        self.account_subject = ''
        supplied = self.headers.get('Authorization', '').encode('utf-8')
        if self.trusted_identity_issuer:
            subjects = self.headers.get_all('X-Mahjong16-Subject', [])
            # shortcut: a pre-rename gateway sets X-Qinghe-Subject and passes the new name
            # through from clients, so refuse every request until the gateway is updated.
            if (self.headers.get('X-Qinghe-Subject') is not None
                    or not self.access_authorization
                    or not secrets.compare_digest(supplied, self.access_authorization)
                    or len(subjects) != 1 or not 1 <= len(subjects[0]) <= 255
                    or any(not 33 <= ord(char) <= 126 or char == ',' for char in subjects[0])):
                self.send_response(401)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', '0')
                self.end_headers()
                self.close_connection = True
                return False
            self.account_subject = subjects[0]
            return True
        if not self.access_authorization:
            return True
        path = urlsplit(self.path).path
        if self.command == 'POST' and path == '/access/login':
            self.access_login()
            return False
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get('Cookie', ''))
        except CookieError:
            cookies.clear()
        token = self.cookie_value(cookies, self.access_cookie)
        expires, _, signature = token.partition('.')
        valid_cookie = (expires.isascii() and expires.isdigit() and len(expires) <= 10
                        and time.time() < int(expires) <= time.time() + 86400
                        and signature.isascii()
                        and secrets.compare_digest(signature, self.access_signature(expires)))
        if valid_cookie:
            return True
        # Only this username can match, so ignore Basic credentials meant for an outer proxy.
        status = self.check_passcode(supplied) if supplied.startswith(b'Basic ZnJpZW5kO') else 401
        if status != 200:
            if self.command in ('GET', 'HEAD') and path in ('/', '/access/login'):
                self.access_form(target=self.path)
                return False
            self.send_response(status)
            self.send_header('Cache-Control', 'no-store')
            if status == 429:
                self.send_header('Retry-After', str(self.access_wait() or 1))
            self.send_header('Content-Length', '0')
            self.end_headers()
            self.close_connection = True
            return False
        return True

    def cookie_value(self, cookies: SimpleCookie, name: str) -> str:
        """Read a cookie, falling back to its pre-rename name so players keep their seat."""
        for key in (name, self.legacy_cookies[name]):
            if key in cookies:
                return cookies[key].value
        return ''

    def access_signature(self, expires: str) -> str:
        """Sign the access expiry with the configured passcode."""
        return hmac.new(self.access_authorization, expires.encode(), 'sha256').hexdigest()

    def access_wait(self) -> int:
        """Return the whole seconds left before another passcode may be tried."""
        return math.ceil(max(0.0, self.access_blocked_until - time.monotonic()))

    def check_passcode(self, supplied: bytes) -> int:
        """Return 200, 401 or 429; while blocked, even the right passcode is refused."""
        handler = type(self)
        with handler.access_lock:
            if self.access_wait():
                return 429
            if secrets.compare_digest(supplied, self.access_authorization):
                return 200
            handler.access_failures += 1
            if handler.access_failures >= MAX_PASSCODE_FAILURES:
                handler.access_failures = 0
                handler.access_blocked_until = time.monotonic() + PASSCODE_WAIT_SECONDS
                return 429
            return 401

    def access_form(self, status: int = 200, target: str = '/') -> None:
        """Show the passcode form, keeping the requested page for after the sign-in."""
        page = (WEB_ROOT / 'access.html').read_text(encoding='utf-8')
        wait = self.access_wait() or 1
        error = {401: '通行碼不正確，請再試一次。',
                 429: f'猜錯太多次，請等 {wait} 秒後再試。'}.get(status, '')
        page = page.replace('<!--error-->', error)
        page = page.replace('<!--next-->', html.escape(login_target(target)))
        payload = page.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        if status == 429:
            self.send_header('Retry-After', str(wait))
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(payload)
        self.close_connection = True

    def access_login(self) -> None:
        """Use a native HTML form and a signed cookie, without browser auth dialogs."""
        origin = self.headers.get('Origin')
        if (self.headers.get_content_type() != 'application/x-www-form-urlencoded' or
                (origin and urlsplit(origin).netloc != self.headers.get('Host'))):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 4096:
                raise ValueError
            form = parse_qs(self.rfile.read(length).decode('utf-8'))
            password = form.get('password', [''])[0]
            target = login_target(form.get('next', ['/'])[0])
        except (ValueError, UnicodeError):
            self.send_error(400)
            return
        supplied = b'Basic ' + base64.b64encode(f'friend:{password}'.encode('utf-8'))
        status = self.check_passcode(supplied)
        if status != 200:
            self.access_form(status, target)
            return
        # Only a form login ends the run: a script that sends the header with every request
        # would otherwise keep clearing the count for someone else who is guessing.
        with self.access_lock:
            type(self).access_failures = 0
        expires = str(int(time.time()) + 86400)
        host = urlsplit('http://' + self.headers.get('Host', '')).hostname
        secure = '' if host in ('127.0.0.1', 'localhost', '::1') else '; Secure'
        self.send_response(303)
        self.send_header('Location', target)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Set-Cookie',
                         f'{self.access_cookie}={expires}.{self.access_signature(expires)}; '
                         f'HttpOnly; SameSite=Strict; Path=/; Max-Age=86400{secure}')
        self.send_header('Content-Length', '0')
        self.end_headers()
        self.close_connection = True

    def send_head(self):
        """Serve only public files within the web root, including resolved links."""
        path = unquote(urlsplit(self.path).path)
        target = Path(self.translate_path(self.path)).resolve()
        if target.is_dir():
            for index in ('index.html', 'index.htm'):
                candidate = target / index
                if candidate.is_file():
                    target = candidate.resolve()
                    break
        if (any(part.startswith('.') for part in path.split('/') if part) or
                not target.is_relative_to(WEB_ROOT.resolve())):
            self.send_error(404)
            return None
        return super().send_head()

    def list_directory(self, path):
        self.send_error(404)
        return None

    def identity(self) -> str:
        """Resolve verified accounts before considering anonymous browser cookies."""
        if self.sid:
            return self.sid
        if self.trusted_identity_issuer:
            try:
                self.player_id = self.record_store.account_player_id(
                    self.trusted_identity_issuer, self.account_subject)
            except sqlite3.Error as error:
                raise RecordingError('玩家身分暫時無法保存，請稍後再試。') from error
            sid = 'account:' + self.player_id
        else:
            cookies = SimpleCookie()
            try:
                cookies.load(self.headers.get('Cookie', ''))
            except CookieError:
                cookies.clear()
            sid = self.cookie_value(cookies, self.cookie_name)
            if self.record_store is not None and sid:
                self.player_id = self.record_store.browser_player_id(sid)
        with self.session_lock:
            now = time.monotonic()
            if sid not in self.sessions:
                if len(self.sessions) >= 1000:
                    for expired, seen in list(self.session_seen.items()):
                        if now - seen > 3600:
                            table = self.sessions.get(expired)
                            if table is not None:
                                with table.lock:
                                    table.interrupt_recording('session_expired')
                            self.sessions.pop(expired, None)
                            self.session_seen.pop(expired, None)
                    if len(self.sessions) >= 1000:
                        raise ValueError('目前連線已滿，請稍後再試。')
                if not self.trusted_identity_issuer and not self.player_id:
                    sid = secrets.token_urlsafe(24)
                    self.new_identity = True
                    if self.record_store is not None:
                        self.player_id = self.record_store.browser_player_id(sid, create=True)
                self.sessions[sid] = None
            self.session_seen[sid] = now
        self.sid = sid
        return sid

    def practice_heads(self) -> list[dict]:
        """List the newest saved hand for each of this player's practice tables."""
        if self.record_store is None or self.player_id is None:
            return []
        return self.record_store.session_hands(self.player_id, heads=True, practice_only=True)

    def table(self, expected: str | None = None) -> tuple[str, WebTable]:
        """Resolve the current practice table or restore the specified current table."""
        sid = self.identity()
        with self.session_lock:
            current = self.sessions[sid]
            if current is None:
                selected = (self.record_store.selected_practice(self.player_id)
                            if self.record_store and self.player_id else None)
                if expected is not None and expected != selected:
                    raise ValueError('這張牌桌已切換或結束，可從首頁重新選擇。')
                # Legacy records remain history, not abandoned resumable deals.
                heads = [item for item in self.practice_heads()
                         if item['recovery_version'] is not None]
                head = next((item for item in heads if item['table_id'] == selected), None)
                if head is None and heads and expected is None:
                    head = heads[-1]
                if head is not None:
                    documents = self.record_store.player_records(
                        self.player_id, hand_id=head['hand_id'])
                    from app.web_records import can_resume

                    if not documents or not can_resume(
                            documents[0], self.record_store, self.player_id):
                        raise PracticeRecoveryBlocked()
                    try:
                        current = WebTable.restore(documents[0], self.record_store,
                                                   ai_service=self.ai_service)
                    except ValueError as error:
                        raise PracticeRecoveryBlocked() from error
                else:
                    current = WebTable(record_store=self.record_store,
                                       player_id=self.player_id, waiting=True,
                                       ai_service=self.ai_service)
                    if expected is not None:
                        current.table_id = expected  # An explicitly selected, undealt table.
                if self.record_store and self.player_id:
                    self.record_store.select_practice(self.player_id, current.table_id)
                self.sessions[sid] = current
            elif expected is not None and current.table_id != expected:
                raise ValueError('這張牌桌已切換或結束，可從首頁重新選擇。')
            return sid, current

    def resumable_practice_heads(self) -> list[dict]:
        """Offer only compatible heads with a retained practice seat."""
        from app.web_records import head_is_resumable

        return [head for head in reversed(self.practice_heads()) if head_is_resumable(head)]

    def home(self, sid: str) -> dict:
        """Read entry choices without restoring a game or touching a room seat."""
        try:
            room_code = self.rooms.get(sid).code
        except ValueError:
            room_code = None
        with self.session_lock:
            heads = self.resumable_practice_heads()
            pending = next((head for head in heads if head['status'] != 'completed'), None)
            current = self.sessions.get(sid)
            selected = (self.record_store.selected_practice(self.player_id)
                        if self.record_store and self.player_id else None)
            head = pending or next((head for head in heads if head['table_id'] == selected),
                                   heads[0] if heads else None)
            practice = None
            if head is not None:
                practice = {'id': head['table_id'], 'hand_id': head['hand_id'],
                            'round': head['round']}
            elif current is not None and not current.waiting:
                practice = {'id': current.table_id, 'hand_id': None, 'round': current.round}
            live_unfinished = current is not None and not current.waiting and not current.env.done
        return {'room_code': room_code, 'practice': practice,
                'can_start_practice': not (room_code or pending or live_unfinished)}

    def new_practice(self, sid: str, table: WebTable | None) -> dict:
        """Open a new table explicitly, retaining all saved deals and their original IDs."""
        if any(head['status'] != 'completed' for head in self.resumable_practice_heads()):
            raise ValueError('另有尚未打完的單人牌局，請從紀錄返回完成。')
        if table is None:
            table = WebTable(record_store=self.record_store, player_id=self.player_id,
                             waiting=True, ai_service=self.ai_service)
        else:
            table.new_table(waiting=True)
        if self.record_store and self.player_id:
            self.record_store.select_practice(self.player_id, table.table_id)
        self.sessions[sid] = table
        return table.snapshot()

    def table_header(self, name: str) -> str | None:
        """Read a stale-tab guard header, also under its pre-rename name from open tabs."""
        # shortcut: drop the X-Qinghe- fallback once open tabs have reloaded the renamed app.js.
        return self.headers.get('X-Mahjong16-' + name) or self.headers.get('X-Qinghe-' + name)

    def room_for_table_write(self, sid: str) -> WebRoom | None:
        """Reject delayed writes aimed at a previous table."""
        expected_room = self.table_header('Room')
        expected_practice = self.table_header('Session')
        try:
            room = self.rooms.get(sid)
        except ValueError:
            room = None
        if ((expected_room and (room is None or room.code != expected_room))
                or (expected_practice and room is not None)):
            raise ValueError('牌桌已在其他分頁切換，請重新整理後操作。')
        return room

    def respond(self, data: dict, sid: str, status: int = 200) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        if sid and not self.trusted_identity_issuer:
            secure = '; Secure' if self.headers.get('X-Forwarded-Proto') == 'https' else ''
            self.send_header('Set-Cookie',
                             f'{self.cookie_name}={sid}; HttpOnly; SameSite=Strict; '
                             f'Max-Age=31536000; Path=/{secure}')
        try:
            self.end_headers()
            self.wfile.write(payload)
        except ConnectionError:
            pass  # A disconnected player will obtain a fresh snapshot on reconnect.

    def do_GET(self) -> None:
        path = urlsplit(self.path)
        if path.path not in ('/api/state', '/api/room/state', '/api/history', '/api/replay',
                             '/api/sessions', '/api/session', '/api/home'):
            super().do_GET()
            return
        self.get_api(path)

    def wait_for_room(self, room: WebRoom, sid: str, parameters: dict) -> bool:
        """Wait under the room condition. Return true for a delayed retry."""
        if not self.rooms.stopping:
            room.changed.wait(timeout=20)
        return False

    def get_api(self, path: SplitResult) -> None:
        """Serve a recognized read endpoint."""
        sid = ''
        try:
            if path.path == '/api/home':
                sid = self.identity()
                self.respond(self.home(sid), sid)
            elif path.path in ('/api/history', '/api/replay', '/api/sessions', '/api/session'):
                from app.web_records import (
                    history, replay_frames, session_summary, session_statistics,
                )

                sid = self.identity()
                if self.record_store is None or self.player_id is None:
                    raise ValueError('目前未啟用牌譜保存。')
                if path.path == '/api/sessions':
                    data = {'sessions': [session_summary(head) for head in reversed(
                        self.record_store.session_hands(self.player_id, heads=True))]}
                elif path.path == '/api/session':
                    table_id = parse_qs(path.query).get('session_id', [''])[0]
                    data = session_statistics(self.record_store, self.player_id, table_id)
                elif path.path == '/api/history':
                    data = {'hands': history(self.record_store, self.player_id)}
                else:
                    hand_id = parse_qs(path.query).get('hand_id', [''])[0]
                    documents = self.record_store.player_records(self.player_id, hand_id=hand_id)
                    if not documents:
                        raise ValueError('找不到你的牌局紀錄。')
                    view = parse_qs(path.query).get('view', [None])[0]
                    viewer = None if view is None else int(view)
                    data = {'frames': replay_frames(documents[0], self.player_id, viewer)}
                self.respond(data, sid)
            elif path.path == '/api/state':
                sid = self.identity()
                expected = parse_qs(path.query).get('table', [None])[0]
                try:
                    room = self.rooms.get(sid)
                except ValueError:
                    with self.session_lock:
                        sid, table = self.table(expected)
                        with table.lock:
                            playback = []
                            table.advance(playback)
                            data = {**table.snapshot(), 'playback': playback}
                else:
                    if expected is not None:
                        raise ValueError('請先離開目前房間。')
                    with room.changed:
                        room.touch(sid)
                        data = room.snapshot(sid)
                self.respond(data, sid)
            else:
                sid = self.identity()
                room = self.rooms.get(sid)
                parameters = parse_qs(path.query)
                expected = parameters.get('room', [None])[0]
                if expected is not None and expected != room.code:
                    raise ValueError('目前未在指定的房間。')
                after = int(parameters.get('after', ['-1'])[0])
                with room.changed:
                    room.touch(sid)
                    retry = after == room.version and self.wait_for_room(room, sid, parameters)
                    room.touch(sid)
                    data = room.snapshot(sid)
                    if retry:
                        data['poll_retry'] = True
                self.respond(data, sid)
        except PracticeRecoveryBlocked as error:
            self.respond({'error': str(error), 'code': 'practice_recovery_blocked'}, sid, 400)
        except (RecordingError, sqlite3.Error, OSError) as error:
            self.respond({'error': str(error)}, sid, 503)
        except (ValueError, TypeError) as error:
            self.respond({'error': str(error)}, sid, 400)

    def do_POST(self) -> None:
        if self.path not in ('/api/action', '/api/new', '/api/next', '/api/rooms',
                             '/api/room/join', '/api/room/start', '/api/room/action',
                             '/api/room/next', '/api/room/leave', '/api/preferences',
                             '/api/player/name', '/api/resume', '/api/start', '/api/ai',
                             '/api/practice'):
            self.send_error(404)
            return
        try:
            origin = self.headers.get('Origin')
            if (self.headers.get_content_type() != 'application/json' or
                    (origin and urlsplit(origin).netloc != self.headers.get('Host'))):
                raise ValueError('無效請求來源。')
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 4096:
                raise ValueError('無效請求')
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError('無效請求')
        except OSError as error:
            self.respond({'error': str(error)}, '', 503)
            return
        except (ValueError, TypeError) as error:
            self.respond({'error': str(error)}, '', 400)
            return
        self.post_api(body)

    def post_api(self, body: dict) -> None:
        """Dispatch an operation after the entire request body has arrived."""
        sid = ''
        try:
            if self.path == '/api/practice':
                sid = self.identity()
                try:
                    self.rooms.get(sid)
                except ValueError:
                    pass
                else:
                    raise ValueError('請先離開目前房間。')
                with self.session_lock:
                    current = self.sessions.get(sid)
                    if current is not None and current.waiting:
                        data = current.snapshot()
                    else:
                        if current is not None and not current.env.done:
                            raise ValueError('尚有未打完的單人牌局，請先繼續對局。')
                        data = self.new_practice(sid, current)
                self.respond(data, sid)
                return
            if self.path == '/api/resume':
                from app.web_records import can_resume, viewer_seat

                sid = self.identity()
                if self.record_store is None or self.player_id is None:
                    raise ValueError('目前未啟用牌譜保存。')
                hand_id = body.get('hand_id')
                if not isinstance(hand_id, str):
                    raise ValueError('無效牌局。')
                documents = self.record_store.player_records(self.player_id, hand_id=hand_id)
                if not documents or not can_resume(documents[0], self.record_store, self.player_id):
                    raise ValueError('這份牌譜無法續局，或已有更新的牌局。')
                document = documents[0]
                if document['metadata']['source'] == 'multiplayer':
                    room = self.rooms.recover(sid, self.player_id, document,
                        lambda record: WebTable.restore(record, self.record_store,
                                                       ai_service=self.ai_service),
                        store=self.record_store)
                    with room.changed:
                        data = room.snapshot(sid)
                else:
                    if viewer_seat(document, self.player_id, current=True) != 0:
                        raise ValueError('只能恢復自己的練習桌。')
                    try:
                        self.rooms.get(sid)
                    except ValueError:
                        pass
                    else:
                        raise ValueError('請先離開目前房間。')
                    with self.session_lock:
                        document = self.record_store.player_records(
                            self.player_id, hand_id=hand_id)[0]
                        if not can_resume(document, self.record_store, self.player_id):
                            raise ValueError('此對局已有更新進度，請重新開啟紀錄。')
                        current = self.sessions.get(sid)
                        if (current is None or current.recording_error or
                                current.table_id != document['metadata']['table_id']):
                            restored = WebTable.restore(document, self.record_store,
                                                        ai_service=self.ai_service)
                            if current is not None:
                                with current.lock:
                                    current.cancel_ai()
                            self.sessions[sid] = restored
                        table = self.sessions[sid]
                        self.record_store.select_practice(self.player_id, table.table_id)
                        with table.lock:
                            table.advance()
                            data = table.snapshot()
                self.respond(data, sid)
                return
            if self.path == '/api/player/name':
                name = player_name(body.get('name'))
                if not name:
                    raise ValueError('請輸入顯示名稱。')
                sid = self.identity()
                room = self.room_for_table_write(sid)
                if room is None:
                    with self.session_lock:
                        sid, table = self.table(self.table_header('Session') or None)
                        with table.lock:
                            table.check_recording()
                            table.record_seat(0, {**table.record_players[0], 'name': name})
                            data = table.snapshot()
                else:
                    with room.changed:
                        room.rename(sid, name)
                        data = room.snapshot(sid)
                self.respond(data, sid)
                return
            if self.path == '/api/ai':
                sid = self.identity()
                room = self.room_for_table_write(sid)
                if room is None:
                    with self.session_lock:
                        sid, table = self.table(self.table_header('Session') or None)
                        with table.lock:
                            table.set_ai_levels(body.get('levels'))
                            data = table.snapshot()
                else:
                    with room.changed:
                        room.set_ai_levels(sid, body.get('levels'))
                        data = room.snapshot(sid)
                self.respond(data, sid)
                return
            if self.path == '/api/preferences':
                enabled = body.get('auto_ting_discard')
                if type(enabled) is not bool:
                    raise ValueError('聽牌自動出牌設定必須為開啟或關閉。')
                sid = self.identity()
                room = self.room_for_table_write(sid)
                if room is None:
                    with self.session_lock:
                        sid, table = self.table(self.table_header('Session') or None)
                        with table.lock:
                            table.auto_ting_discard[0] = enabled
                            playback = []
                            table.advance(playback)
                            data = {**table.snapshot(), 'playback': playback}
                else:
                    with room.changed:
                        pid = room.touch(sid)
                        room.table.auto_ting_discard[pid] = enabled
                        data = room.snapshot(sid)
                self.respond(data, sid)
                return
            if self.path.startswith('/api/room'):
                sid = self.identity()
                if self.path == '/api/rooms':
                    room = self.rooms.create(
                        sid, lambda **kwargs: WebTable(
                            **kwargs, record_store=self.record_store, defer_recording=True,
                            ai_service=self.ai_service),
                        body.get('name', ''), player_id=self.player_id)
                elif self.path == '/api/room/join':
                    code = body.get('code')
                    if not isinstance(code, str) or len(code) != 8:
                        raise ValueError('請輸入八碼房號。')
                    room = self.rooms.join(sid, code.upper(), body.get('name', ''),
                                           player_id=self.player_id)
                elif self.path == '/api/room/leave':
                    # A tab left open on an earlier room must not give up the current seat.
                    self.rooms.leave(sid, self.table_header('Room'))
                    self.respond({'left': True}, sid)
                    return
                else:
                    room = self.room_for_table_write(sid) or self.rooms.get(sid)
                    with room.changed:
                        if self.path in ('/api/room/start', '/api/room/next'):
                            room.start(sid, next_hand=self.path.endswith('/next'))
                        else:
                            if type(body.get('version')) is not int:
                                raise ValueError('無效牌局版本。')
                            room.act(sid, body['version'], body.get('request_id'),
                                     body.get('action'))
                with room.changed:
                    data = room.snapshot(sid)
                self.respond(data, sid)
                return
            with self.session_lock:
                sid = self.identity()
                expected = self.table_header('Session') or None
                try:
                    _, table = self.table(expected)
                except PracticeRecoveryBlocked:
                    if self.path != '/api/new' or expected:
                        raise
                    self.respond(self.new_practice(sid, None), sid)
                    return
                with table.lock:
                    if self.path == '/api/new':
                        if not table.env.done:
                            raise ValueError('本局尚未結束，請先打完再開新對局。')
                        data = self.new_practice(sid, table)
                    elif self.path == '/api/start':
                        if not table.waiting:
                            raise ValueError('本桌已開局。')
                        playback = []
                        table.start_hand(playback)  # Bots may act before the player.
                        data = {**table.snapshot(), 'playback': playback}
                    elif self.path == '/api/next':
                        data = table.next_hand()
                    else:
                        data = table.act(body, self.table_header('Decision'))
                    self.respond(data, sid)
        except (RecordingError, sqlite3.Error, OSError) as error:
            self.respond({'error': str(error)}, sid, 503)
        except (ValueError, TypeError, KeyError) as error:
            self.respond({'error': str(error)}, sid, 400)

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(30)


class WebServer(ThreadingHTTPServer):
    """Track sockets so shutdown can unblock I/O and wait for active handlers."""

    block_on_close = False  # Track admitted sockets, including failed thread starts.
    max_connections: int | None = None
    stopping = False

    def __init__(self, address, handler):
        self.connections = set()
        self.connection_lock = threading.Condition()
        super().__init__(address, handler)

    def process_request(self, request, client_address) -> None:
        """Reject excess sockets in the accept loop without starting a worker."""
        with self.connection_lock:
            if self.stopping or (self.max_connections is not None and
                                 len(self.connections) >= self.max_connections):
                request.close()
                return
            self.connections.add(request)
        super().process_request(request, client_address)

    def shutdown_request(self, request) -> None:
        """Also called by the accept loop when thread creation fails."""
        with self.connection_lock:
            self.connections.discard(request)
            if not self.connections:
                self.connection_lock.notify_all()
        super().shutdown_request(request)

    def service_actions(self) -> None:
        """Exit between accepts so a signal cannot interrupt thread creation."""
        if self.stopping:
            raise SystemExit(0)

    def server_close(self) -> None:
        """Interrupt socket I/O and drain handlers before closing the hand store."""
        super().server_close()
        with self.connection_lock:
            for connection in self.connections:
                with suppress(OSError):
                    connection.shutdown(socket.SHUT_RDWR)
            self.connection_lock.wait_for(lambda: not self.connections)


class PublicSocket(socket.socket):
    """HTTP/1.0 uses one read budget and a separate write budget per connection."""

    write_deadline = None

    def _until(self, deadline: float) -> None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        self.settimeout(remaining)

    def recv_into(self, buffer, *args) -> int:
        """Apply the remaining budget on every refill of the buffered request."""
        self._until(self.read_deadline)
        return super().recv_into(buffer, *args)

    def sendall(self, data, *args) -> None:
        """Start timing only once a response is ready, including after a long poll."""
        if self.write_deadline is None:
            self.write_deadline = time.monotonic() + 10
        self._until(self.write_deadline)
        super().sendall(data, *args)


class PublicServer(WebServer):
    """Keep socket addresses and request details out of uncaught error logs."""

    max_connections = 64
    request_queue_size = 64  # A page load opens many connections at once.
    request_timeout = 10

    def get_request(self) -> tuple[PublicSocket, tuple]:
        """Include time spent waiting for the handler thread to run."""
        connection, address = super().get_request()
        deadline = time.monotonic() + self.request_timeout
        client = PublicSocket(self.address_family, fileno=connection.detach())
        client.read_deadline = deadline
        return client, address

    def __init__(self, address, handler):
        if ':' in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, handler)

    def handle_error(self, request, client_address) -> None:
        error = sys.exception()
        if not isinstance(error, (ConnectionError, TimeoutError)):  # Clients leave at any time.
            logging.error('%s', type(error).__name__)


class PublicHandler(WebHandler):
    """Run the usual API with transient header credentials and no persistent store."""

    rooms: PublicRooms
    client_ip_header: str | None = None
    record_store = None
    trusted_identity_issuer = ''
    access_authorization = b''

    def log_message(self, *args) -> None:
        """Request lines can contain room codes."""

    def end_headers(self) -> None:
        """Apply the same policy to the page, APIs, static files and HTTP errors."""
        if getattr(self, '_cache_error', False):
            self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', (
            "default-src 'self'; img-src 'self' blob: data:; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"))
        super().end_headers()

    def send_response(self, code, message=None) -> None:
        """Only successfully served versioned assets are immutable."""
        super().send_response(code, message)
        if getattr(self, '_asset', False) and code in (200, 304):
            version = parse_qs(urlsplit(self.path).query).get('v')
            self.send_header('Cache-Control', 'private, max-age=31536000, immutable'
                             if version else 'no-cache')

    def send_error(self, code, message=None, explain=None) -> None:
        """Do not cache a failed download, even when its URL is versioned."""
        self._cache_error = True
        super().send_error(code, message, explain)

    def send_head(self):
        """Identify public mode before the page reads any browser preferences."""
        target = Path(self.translate_path(self.path)).resolve()
        if target not in (WEB_ROOT, WEB_ROOT / 'index.html'):
            self._asset = True
            return super().send_head()
        page = (WEB_ROOT / 'index.html').read_bytes().replace(b'<html ', b'<html data-public ', 1)
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(page)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        return BytesIO(page)

    def identity(self) -> str:
        """Only the credential validated under the registry lock is authoritative."""
        return self.sid

    def table(self, expected: str | None = None) -> tuple[str, WebTable]:
        """A read or a room credential must never create a practice table."""
        if self.sid not in self.sessions:
            raise ValueError('請先建立單人桌。')
        return super().table(expected)

    def wait_for_room(self, room: WebRoom, sid: str, parameters: dict) -> bool:
        """Keep half the connection budget available to short requests."""
        limit = getattr(self.server, 'max_connections', PublicServer.max_connections) // 2
        return self.rooms.poll(room, sid, limit, parameters.get('passive') == ['1'])

    def get_api(self, path: SplitResult) -> None:
        self._dispatch(path.path, super().get_api, path)

    def post_api(self, body: dict) -> None:
        self._dispatch(self.path, super().post_api, body)

    def respond(self, data: dict, sid: str, status: int = 200) -> None:
        """Defer socket writes until after admission and publication release the lock."""
        if getattr(self, '_dispatching', False):
            self._reply = data, status
        else:
            super().respond(data, '', status)

    def _dispatch(self, path, dispatch, argument) -> None:
        addresses = (self.headers.get_all(self.client_ip_header, []) if self.client_ip_header
                     else [self.client_address[0]])
        tokens = self.headers.get_all('X-Mahjong16-Token', [])
        source = source_ip(addresses)
        code = argument.get('code') if path == '/api/room/join' else None
        try:
            with self.rooms.operation(tokens, path, source, code) as (previous, self.sid):
                if getattr(self.server, 'stopping', False):
                    return
                if path in ('/api/practice', '/api/new'):
                    # Stage the session write until the table and its activity can be published.
                    self.sessions = ({self.sid: self.sessions[self.sid]}
                                     if self.sid in self.sessions else {})
                self._dispatching = True
                dispatch(argument)
                self._dispatching = False
                data, status = self._reply
                del self._reply
                with self.rooms.lock:
                    if path == '/api/room/state':
                        self.rooms.validate(tokens)
                    if status == 200:
                        if path == '/api/practice' and not previous:
                            self.rooms.practice[self.sid] = self.sessions[self.sid]
                        self.rooms.accepted(path, self.sid, previous, data, source,
                                            time.monotonic())
        except PublicError as error:
            data, status = {'error': str(error), 'code': error.code}, error.status
        super().respond(data, '', status)


def public_handler(max_tables: int = 6, max_practice: int = 3, max_players: int = 24,
                   client_ip_header: str | None = None,
                   max_tables_per_ip: int = 2) -> type[PublicHandler]:
    """Bind one registry to all request threads and the scheduler for this server."""
    registry = PublicRooms(max_tables, max_practice, max_players, max_tables_per_ip)

    class Handler(PublicHandler):
        rooms = registry
        sessions = registry.practice
        session_lock = nullcontext()  # PublicRooms.operation already holds the table lock.

    Handler.client_ip_header = client_ip_header
    return Handler


def main() -> None:
    """Start the web table; expose only behind an HTTPS reverse proxy for internet play."""
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--public', action='store_true',
                        help='Allow anonymous play without cookies or hand records.')
    parser.add_argument('--max-connections', type=int, default=PublicServer.max_connections)
    parser.add_argument('--max-tables', type=int, default=6)
    parser.add_argument('--max-practice', type=int, default=3)
    parser.add_argument('--max-tables-per-ip', type=int, default=2)
    parser.add_argument('--max-players', type=int, default=24)
    parser.add_argument('--client-ip-header', help='Single IP header set by a trusted proxy.')
    parser.add_argument('--record-db', type=Path,
                        help='Private SQLite hand records, outside the public web root.')
    parser.add_argument('--access-password-file', type=Path,
                        help='Protect all requests with a passcode read from this file.')
    parser.add_argument('--trusted-identity-issuer',
                        help='Trust the private gateway subject only with its Basic credential.')
    args = parser.parse_args()
    if args.public:
        for name in ('access_password_file', 'trusted_identity_issuer', 'record_db'):
            if getattr(args, name) is not None:
                parser.error('--public cannot be used with --' + name.replace('_', '-'))
        if args.max_connections < 1:
            parser.error('--max-connections must be positive')
        if min(args.max_tables, args.max_practice, args.max_players, args.max_tables_per_ip) < 1:
            parser.error('Public table and player limits must be positive.')
        if args.client_ip_header is not None and (
                not re.fullmatch(r'[A-Za-z0-9-]+', args.client_ip_header)
                or args.client_ip_header.lower() == 'cookie'):
            parser.error('Invalid --client-ip-header')
    if args.trusted_identity_issuer and not args.access_password_file:
        parser.error('--trusted-identity-issuer requires --access-password-file')
    handler = WebHandler
    if args.public:
        handler = public_handler(args.max_tables, args.max_practice, args.max_players,
                                 args.client_ip_header, args.max_tables_per_ip)
    handler.trusted_identity_issuer = args.trusted_identity_issuer or ''
    if args.access_password_file:
        try:
            password = args.access_password_file.read_text(encoding='utf-8').strip()
        except (OSError, UnicodeError):
            parser.error('Cannot read access password file.')
        if len(password) < 16:
            parser.error('Access password must contain at least 16 characters.')
        WebHandler.access_authorization = b'Basic ' + base64.b64encode(
            f'friend:{password}'.encode('utf-8'))
    if not args.public:
        try:
            handler.record_store = HandStore(args.record_db or Path('data/hands.sqlite3'))
        except (OSError, ValueError, sqlite3.Error) as error:
            parser.error(f'Cannot open hand-record database: {error}')
    try:
        server_type = PublicServer if args.public else WebServer
        server = server_type((args.host, args.port), handler)
    except OSError:
        if handler.record_store is not None:
            handler.record_store.close()
        raise
    if args.public:
        server.max_connections = args.max_connections

    def stop_accepting(signum, frame):
        server.stopping = True

    signals = {sig: signal.signal(sig, stop_accepting) for sig in (signal.SIGTERM, signal.SIGINT)}
    handler.ai_service = load_advanced_ai()
    server.daemon_threads = False
    stop = threading.Event()
    scheduler = threading.Thread(target=handler.rooms.run, args=(stop,), daemon=True)
    scheduler.start()
    print(f'mahjong16：http://{args.host}:{args.port}', flush=True)
    try:
        server.serve_forever()
    finally:
        stop.set()
        handler.rooms.wake_polls()
        server.server_close()
        scheduler.join()
        if handler.ai_service is not None:
            handler.ai_service.close()
        if handler.record_store is not None:
            handler.record_store.close()
        for sig, previous in signals.items():
            signal.signal(sig, previous)


if __name__ == '__main__':
    main()
