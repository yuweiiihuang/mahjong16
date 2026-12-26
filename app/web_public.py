"""Ephemeral public tables. Admission, expiry and seat changes share the registry lock."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from ipaddress import IPv6Network, ip_address
import logging
import secrets
import threading
import time
from typing import TYPE_CHECKING

from app.web_rooms import RoomRegistry

if TYPE_CHECKING:
    from app.web import WebTable


class PublicError(ValueError):
    """An admission failure with a stable client response."""

    def __init__(self, message: str, status: int = 400, code: str = '') -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def source_ip(addresses: list[str]) -> str:
    """Group IPv6 by /64 and share one quota for ambiguous proxy input."""
    if len(addresses) != 1 or '%' in addresses[0]:
        return ''
    try:
        address = ip_address(addresses[0].strip())
    except ValueError:
        return ''
    if address.version == 6:
        return str(address.ipv4_mapped or IPv6Network((address, 64), strict=False))
    return str(address)


@dataclass
class Activity:
    table_id: str
    source: str
    opened: float
    operated: float
    seen: float

    def expired(self, now: float, waiting: bool) -> bool:
        """The lobby deadline is absolute, even if the players change settings."""
        return now - self.operated >= 1200 or (waiting and now - self.opened >= 600)


class PublicRooms(RoomRegistry):
    """One live seat per credential, either in practice or in a shared room."""

    MAX_BUCKETS = 4096

    def __init__(self, max_tables: int, max_practice: int, max_players: int,
                 max_tables_per_ip: int) -> None:
        super().__init__()
        self.lock = threading.RLock()
        self.max_rooms = max_tables
        self.max_practice = max_practice
        self.max_players = max_players
        self.max_tables_per_ip = max_tables_per_ip
        self.practice: dict[str, WebTable] = {}
        self.activity: dict[WebTable, Activity] = {}
        self.attempts: OrderedDict[tuple[str, bool], list[float]] = OrderedDict()

    def _limit(self, source: str, join: bool, now: float) -> None:
        key = (source, join)
        recent = [t for t in self.attempts.get(key, ()) if now - t < 60]
        if len(recent) >= (10 if join else 5):
            action = '加入房間' if join else '開桌'
            raise PublicError(f'{action}次數過多，請稍後再試。', 429)
        if not recent and len(self.attempts) >= self.MAX_BUCKETS:
            raise PublicError('目前請求過多，請稍後再試。', 429)
        self.attempts[key] = [*recent, now]
        self.attempts.move_to_end(key)

    def validate(self, tokens: list[str]) -> str:
        """Never replace an unrecognized credential implicitly, even on entry."""
        if not tokens:
            return ''
        sid = tokens[0]
        if len(tokens) != 1 or (sid not in self.practice and sid not in self.memberships):
            raise PublicError('座位已失效，請重新開桌或加入房間。', 401, 'public_token_expired')
        return sid

    def admit(self, path: str, sid: str, source: str, now: float) -> str:
        """Check quotas immediately before dispatch, without reserving failed entries."""
        join = path == '/api/room/join'
        if not join and path not in ('/api/practice', '/api/rooms', '/api/new'):
            if not sid and path != '/api/home':
                raise PublicError('請先開桌或加入房間。')
            return sid
        if path == '/api/new' and sid not in self.practice:
            raise PublicError('請先建立單人桌。')
        self._limit(source, join, now)
        if sid in self.memberships:
            return sid
        if not sid and len(self.practice) + len(self.memberships) >= self.max_players:
            raise PublicError('目前玩家人數已滿，請稍後再試。')
        if not join and not sid and len(self.practice) + len(self.rooms) >= self.max_rooms:
            raise PublicError('目前牌桌已滿，請稍後再試。')
        current = self.practice.get(sid)
        if not join and not (current and path == '/api/practice' and current.waiting):
            held = sum(a.source == source for table, a in self.activity.items()
                       if table is not current)
            if held >= self.max_tables_per_ip:
                raise PublicError('此來源的牌桌數已達上限，請稍後再試。')
        if path in ('/api/practice', '/api/new'):
            if not sid and len(self.practice) >= self.max_practice:
                raise PublicError('目前單人桌已滿，請稍後再試。')
            if sid:
                return sid
        return secrets.token_urlsafe(32)

    def accepted(self, path: str, sid: str, previous: str, data: dict,
                 source: str, now: float) -> None:
        """Publish credentials only after seating succeeds. Reads renew presence only."""
        if not sid:
            return
        if sid != previous:
            if previous:
                self._drop_practice(previous)
            data['token'] = sid
        room = self.rooms.get(self.memberships.get(sid))
        if room:
            table = room.table
            # A pending reply binds the seat but is private to its sender.
            if data.get('reaction_choice') and not any(
                    player == room.record_ids[sid] for player, _ in room.requests):
                data.update(reaction_choice=None, reaction_actions=[])
            if path == '/api/rooms':
                room.changed = threading.Condition(self.lock)
                table.room_checkpoint = None
        elif sid in self.practice:
            table = self.practice[sid]
            if table.public_moves is None:
                table.public_moves = 0
                data['decision_token'] = table.decision_token()
            if path != '/api/home':
                data['session_id'] = table.table_id
        else:
            return
        activity = self.activity.get(table)
        if activity is None or (not room and activity.table_id != table.table_id):
            self.activity[table] = activity = Activity(table.table_id, source, now, now, now)
        activity.seen = now
        if path not in ('/api/home', '/api/state', '/api/room/state'):
            activity.operated = now

    def _drop_practice(self, sid: str) -> None:
        table = self.practice.pop(sid)
        table.cancel_ai()
        del self.activity[table]

    def leave(self, sid: str, code: str | None = None, *, expired: bool = False) -> None:
        """Remove private seat data before a bot or another player can take over."""
        room = self.get(sid)
        if code and room.code != code:
            raise ValueError('目前未在指定的房間。')
        pid = room.seats.index(sid)
        super().leave(sid, code)
        room.record_ids.pop(sid)
        room.table.auto_ting_discard[pid] = True
        if not any(room.seats):
            del self.rooms[room.code]
            del self.activity[room.table]
        elif not expired:
            self.activity[room.table].operated = time.monotonic()

    def expire(self, now: float) -> None:
        """Run under the admission lock both on requests and during quiet periods."""
        while self.attempts and now - next(iter(self.attempts.values()))[-1] >= 60:
            self.attempts.popitem(last=False)
        for sid, table in list(self.practice.items()):
            activity = self.activity[table]
            if now - activity.seen >= 300 or activity.expired(now, table.waiting):
                self._drop_practice(sid)
        for room in list(self.rooms.values()):
            activity = self.activity[room.table]
            expired = activity.expired(now, not room.started)
            for sid, seen in list(room.seen.items()):
                if expired or now - seen >= 300:
                    self.leave(sid, expired=True)

    def _tick(self, now: float) -> None:
        self.expire(now)
        for room in self.rooms.values():
            try:
                room.tick(now)
            except Exception:
                logging.error('Public room tick failed')
                room.table.recording_error = True
                room.publish()

    def run(self, stop: threading.Event) -> None:
        """Drive bots and expiry without retaining a discarded table between ticks."""
        while not stop.wait(.1):
            with self.lock:
                self._tick(time.monotonic())
