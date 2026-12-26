"""Ephemeral public tables. Admission, expiry and seat changes share the registry lock."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from ipaddress import IPv6Network, ip_address
import logging
import secrets
import threading
import time
from typing import TYPE_CHECKING, Callable, Iterator

from app.web_rooms import RoomRegistry, WebRoom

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
        self.admission = threading.Lock()
        self.max_rooms = max_tables
        self.max_practice = max_practice
        self.max_players = max_players
        self.max_tables_per_ip = max_tables_per_ip
        self.practice: dict[str, WebTable] = {}
        self.activity: dict[WebTable, Activity] = {}
        self.attempts: OrderedDict[tuple[str, bool], list[float]] = OrderedDict()
        self.polls: dict[str, object] = {}

    def poll(self, room: WebRoom, sid: str, limit: int, passive: bool) -> bool:
        """Replace a seat's waiter under room.changed. Passive tabs never displace it."""
        ticket = object()
        with self.lock:
            if sid in self.polls:
                if passive:
                    return True
                room.changed.notify_all()
            elif len(self.polls) >= limit:
                return True
            self.polls[sid] = ticket
        version = room.version
        try:
            room.changed.wait_for(lambda: self.stopping or room.version != version
                                  or self.polls.get(sid) is not ticket, timeout=20)
            return self.polls.get(sid) is not ticket
        finally:
            with self.lock:
                if self.polls.get(sid) is ticket:
                    del self.polls[sid]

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
                table.room_checkpoint = None
        elif sid in self.practice:
            table = self.practice[sid]
            if table.public_moves is None:
                table.lock = threading.RLock()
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

    def create(self, sid: str, table_factory: Callable[..., WebTable], name: str = '', *,
               player_id: str | None = None) -> WebRoom:
        """Build the initial deal outside the registry while admission protects quotas."""
        with self.lock:
            if sid in self.memberships:
                raise ValueError('請先離開目前房間。')
        table = table_factory(human_pids={0, 1, 2, 3})
        return super().create(sid, lambda **kwargs: table, name, player_id=player_id)

    def _drop_practice(self, sid: str) -> None:
        table = self.practice.pop(sid)
        table.cancel_ai()
        del self.activity[table]

    def leave(self, sid: str, code: str | None = None, *, expired: bool = False) -> None:
        """Remove private seat data before a bot or another player can take over."""
        with self.lock:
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

    def _expire_room(self, room: WebRoom, now: float) -> None:
        expired = self.activity[room.table].expired(now, not room.started)
        for sid, seen in list(room.seen.items()):
            if expired or now - seen >= 300:
                self.leave(sid, expired=True)

    def _expire_practice(self, sid: str, table: WebTable, now: float) -> None:
        activity = self.activity[table]
        if now - activity.seen >= 300 or activity.expired(now, table.waiting):
            self._drop_practice(sid)

    @contextmanager
    def operation(self, tokens: list[str], path: str, source: str,
                  code: object) -> Iterator[tuple[str, str]]:
        """Serialize competing admissions through publication without blocking live games."""
        entry = path in ('/api/rooms', '/api/room/join', '/api/practice', '/api/new')
        if entry:
            self.expire(time.monotonic())
        join = path == '/api/room/join' and isinstance(code, str) and len(code) == 8
        with self.lock:
            sid = self.validate(tokens)
            table = self.practice.get(sid)
            room = self.rooms.get(self.memberships.get(sid))
            if join and not room:
                room = self.rooms.get(code.upper())
                if room and room.table not in self.activity:
                    room = None
        # Lock order: practice, room, admission, registry. Revalidate after waiting.
        with (table.lock if table else nullcontext(),
              room.changed if room else nullcontext(),
              self.admission if entry else nullcontext()):
            with self.lock:
                now = time.monotonic()
                if table and self.practice.get(sid) is table:
                    self._expire_practice(sid, table, now)
                if room and self.rooms.get(room.code) is room:
                    self._expire_room(room, now)
                self.validate(tokens)
                admitted = self.admit(path, sid, source, now)
                if join and sid not in self.memberships and (
                        room is None or self.rooms.get(code.upper()) is not room):
                    raise PublicError('找不到房間，可能已結束。')
            yield sid, admitted

    def expire(self, now: float, *, tick: bool = False) -> None:
        """Skip busy tables. Their requests renew activity before releasing the table lock."""
        with self.lock:
            while self.attempts and now - next(iter(self.attempts.values()))[-1] >= 60:
                self.attempts.popitem(last=False)
            practices = list(self.practice.items())
            rooms = list(self.rooms.values())
        for sid, table in practices:
            if table.lock.acquire(blocking=False):
                try:
                    with self.lock:
                        if self.practice.get(sid) is table:
                            self._expire_practice(sid, table, now)
                finally:
                    table.lock.release()
        for room in rooms:
            if not room.changed.acquire(blocking=False):
                continue
            try:
                with self.lock:
                    if room.table not in self.activity:
                        continue
                    self._expire_room(room, now)
                if tick and any(room.seats):
                    try:
                        room.tick(now)
                    except Exception:
                        logging.error('Public room tick failed')
                        room.table.recording_error = True
                        room.publish()
            finally:
                room.changed.release()

    def run(self, stop: threading.Event) -> None:
        """Drive bots and expiry without retaining a discarded table between ticks."""
        while not stop.wait(.1):
            self.expire(time.monotonic(), tick=True)
