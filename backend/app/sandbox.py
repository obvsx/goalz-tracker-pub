"""Live demo: every visitor works in a private copy of the demo database.

On with GOALZ_SANDBOX=1. A visitor gets a random id in a cookie with the first page; their
database (goalz_sbx_<id>) is copied from the template database (GOALZ_SANDBOX_TEMPLATE,
built by `python demo_sandbox.py prepare`) on their first API call, so crawlers that only
read pages never create one. Copies idle for GOALZ_SANDBOX_IDLE seconds (an hour) are
dropped; at most GOALZ_SANDBOX_MAX exist (the least recently used goes first), and one
address may start at most GOALZ_SANDBOX_PER_IP new ones an hour.

Behind a proxy, run uvicorn with --proxy-headers --forwarded-allow-ips 127.0.0.1 and have the
proxy set X-Forwarded-For, so the per-address limit sees visitors, not the proxy.

DATABASE_URL names the control database: the app only uses it to create and drop copies.
Its role needs CREATEDB.
"""
from __future__ import annotations

import os
import re
import secrets
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Iterator

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

ENABLED = os.environ.get("GOALZ_SANDBOX") == "1"
TEMPLATE = os.environ.get("GOALZ_SANDBOX_TEMPLATE", "goalz_demo_template")
PREFIX = os.environ.get("GOALZ_SANDBOX_PREFIX", "goalz_sbx_")
IDLE_SECONDS = int(os.environ.get("GOALZ_SANDBOX_IDLE", "3600"))
MAX_SANDBOXES = int(os.environ.get("GOALZ_SANDBOX_MAX", "100"))
PER_IP_HOUR = int(os.environ.get("GOALZ_SANDBOX_PER_IP", "20"))
TOTAL_HOUR = int(os.environ.get("GOALZ_SANDBOX_PER_HOUR", "200"))
# A copy used within this many seconds is never dropped to make room for a new one.
KEEP_RECENT = 600
MAX_ENGINES = 20
COOKIE = "goalz_sandbox"
_ID = re.compile(r"[0-9a-f]{16}")
_NAME = re.compile(r"[a-z0-9_]+")


class TooManySandboxes(Exception):
    """This address started too many copies this hour (429)."""


class DemoFull(Exception):
    """Every copy is in recent use, or too many were started this hour overall (503)."""


class Sandboxes:
    def __init__(self, control_url: str, template: str = TEMPLATE, prefix: str = PREFIX,
                 idle_seconds: int = IDLE_SECONDS, max_sandboxes: int = MAX_SANDBOXES,
                 per_ip_hour: int = PER_IP_HOUR, total_hour: int = TOTAL_HOUR):
        for n in (template, prefix):
            if not _NAME.fullmatch(n):
                raise ValueError("database names are lower-case letters, digits and _: %r" % n)
        self.url = make_url(control_url)
        self.template, self.prefix = template, prefix
        self.idle, self.max, self.per_ip, self.total = idle_seconds, max_sandboxes, per_ip_hour, total_hour
        self.admin = create_engine(self.url, isolation_level="AUTOCOMMIT", pool_size=1, max_overflow=1)
        self.seen: dict[str, float] = {}          # id -> last use
        self.engines: OrderedDict[str, Engine] = OrderedDict()
        self.starts: dict[str, deque] = {}        # address -> times of new copies
        self.all_starts: deque = deque()          # times of every new copy
        self.lock = threading.RLock()
        self.locks: dict[str, threading.Lock] = {}

    # ---- names
    @staticmethod
    def new_id() -> str:
        return secrets.token_hex(8)

    @staticmethod
    def valid(sid: str | None) -> bool:
        return bool(sid) and bool(_ID.fullmatch(sid))

    def db_name(self, sid: str) -> str:
        assert self.valid(sid)
        return self.prefix + sid

    def existing(self) -> list[str]:
        with self.admin.connect() as c:
            rows = c.execute(text("SELECT datname FROM pg_database WHERE datname LIKE :p"),
                             {"p": self.prefix.replace("_", r"\_") + "%"}).scalars().all()
        return [r[len(self.prefix):] for r in rows if self.valid(r[len(self.prefix):])]

    # ---- use
    def engine(self, sid: str, address: str = "") -> Engine:
        """The visitor's database, copied from the template if it doesn't exist yet."""
        with self.lock:
            lock = self.locks.setdefault(sid, threading.Lock())
        try:
            with lock:
                return self._engine(sid, address)
        finally:
            with self.lock:
                if sid not in self.seen:  # creation refused: keep no state for this id
                    self.locks.pop(sid, None)

    def _engine(self, sid: str, address: str) -> Engine:
        with self.lock:
            eng = self.engines.get(sid)
            if eng is not None:
                self.seen[sid] = time.time()
                self.engines.move_to_end(sid)
                return eng
        if sid not in self.existing():
            self._create(sid, address)
        eng = create_engine(self.url.set(database=self.db_name(sid)), pool_size=2, max_overflow=2,
                            pool_pre_ping=True)
        with self.lock:
            self.seen[sid] = time.time()
            self.engines[sid] = eng
            while len(self.engines) > MAX_ENGINES:
                _old, e = self.engines.popitem(last=False)
                e.dispose()
        return eng

    def _create(self, sid: str, address: str) -> None:
        now = time.time()
        with self.lock:
            for key in list(self.starts):  # forget addresses with no start in the last hour
                q = self.starts[key]
                while q and now - q[0] > 3600:
                    q.popleft()
                if not q:
                    del self.starts[key]
            while self.all_starts and now - self.all_starts[0] > 3600:
                self.all_starts.popleft()
            if len(self.starts.get(address, ())) >= self.per_ip:
                raise TooManySandboxes()
            if len(self.all_starts) >= self.total:
                raise DemoFull()
        live = self.existing()
        if len(live) >= self.max:
            # make room only from copies nobody used recently
            spare = sorted((s for s in live if now - self.seen.get(s, 0) > KEEP_RECENT),
                           key=lambda s: self.seen.get(s, 0))
            need = len(live) - self.max + 1
            if len(spare) < need:
                raise DemoFull()
            for s in spare[:need]:
                self.drop(s)
        with self.lock:
            self.starts.setdefault(address, deque()).append(now)
            self.all_starts.append(now)
        with self.admin.connect() as c:
            c.execute(text('CREATE DATABASE "%s" TEMPLATE "%s"' % (self.db_name(sid), self.template)))

    def drop(self, sid: str) -> None:
        with self.lock:
            eng = self.engines.pop(sid, None)
            self.seen.pop(sid, None)
            self.locks.pop(sid, None)
        if eng is not None:
            eng.dispose()
        with self.admin.connect() as c:
            c.execute(text('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % self.db_name(sid)))

    def sweep(self) -> list[str]:
        """Drops the copies idle for longer than the limit; returns their ids. A copy found in
        the database but not in memory (after a restart) counts as used now."""
        now = time.time()
        dropped = []
        for sid in self.existing():
            with self.lock:
                last = self.seen.setdefault(sid, now)
            if now - last > self.idle:
                self.drop(sid)
                dropped.append(sid)
        return dropped

    def session(self, sid: str, address: str = "") -> Session:
        return sessionmaker(bind=self.engine(sid, address), autoflush=False, expire_on_commit=False)()


_sandboxes: Sandboxes | None = None


def sandboxes() -> Sandboxes:
    global _sandboxes
    if _sandboxes is None:
        _sandboxes = Sandboxes(settings.database_url)
    return _sandboxes


def get_session(request: Request) -> Iterator[Session]:
    """Replaces app.db.get_session when the sandbox is on."""
    session = sandboxes().session(request.state.sandbox, request.client.host if request.client else "")
    try:
        yield session
    finally:
        session.close()


def install(app, base_path: str) -> None:
    """Hooks the sandbox into the app: the cookie on every response, the per-visitor session for
    every API call, a 429 when an address starts too many copies, and the hourly sweep."""
    from app.db import get_session as plain_session
    app.dependency_overrides[plain_session] = get_session

    @app.exception_handler(TooManySandboxes)
    async def too_many(_request: Request, _exc: TooManySandboxes):
        return JSONResponse({"detail": "Too many new demo sessions from your address; try again in an hour."},
                            status_code=429)

    @app.exception_handler(DemoFull)
    async def full(_request: Request, _exc: DemoFull):
        return JSONResponse({"detail": "The demo is busy right now; try again in a few minutes."},
                            status_code=503, headers={"Retry-After": "300"})

    @app.middleware("http")
    async def sandbox_cookie(request: Request, call_next):
        sid = request.cookies.get(COOKIE)
        fresh = not Sandboxes.valid(sid)
        if fresh:
            sid = Sandboxes.new_id()
        request.state.sandbox = sid
        response = await call_next(request)
        if fresh:
            response.set_cookie(COOKIE, sid, httponly=True, samesite="lax", path=base_path or "/",
                                secure=base_path != "")
        return response

    def sweeper():
        while True:
            time.sleep(300)
            try:
                sandboxes().sweep()
            except Exception:  # noqa: BLE001 - the sweep retries in 5 minutes
                pass

    threading.Thread(target=sweeper, name="sandbox-sweep", daemon=True).start()
