"""The live demo's private copy per visitor (app/sandbox.py), on a real server and Postgres."""
import http.cookiejar
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from app.config import settings
from app.sandbox import Sandboxes

BACKEND = Path(__file__).resolve().parent.parent
PORT = 8014
URL = f"http://127.0.0.1:{PORT}"
TEMPLATE, PREFIX = "goalz_testsbx_template", "goalz_testsbx_"


class Visitor:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, path, method="GET", body=None):
        req = urllib.request.Request(URL + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=20) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def json(self, path, **kw):
        status, body = self.call(path, **kw)
        assert status == 200, (status, body)
        return json.loads(body)


@pytest.fixture(scope="module")
def sandbox_server():
    import demo_sandbox
    sb = Sandboxes(settings.test_database_url, template=TEMPLATE, prefix=PREFIX)
    demo_sandbox.prepare(sb)
    env = dict(os.environ, DATABASE_URL=settings.test_database_url, GOALZ_SANDBOX="1",
               GOALZ_SANDBOX_TEMPLATE=TEMPLATE, GOALZ_SANDBOX_PREFIX=PREFIX, GOALZ_SANDBOX_PER_IP="3")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)],
                            cwd=BACKEND, env=env)
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                urllib.request.urlopen(URL + "/api/health", timeout=1).read()
                break
            except (urllib.error.URLError, OSError):
                time.sleep(0.2)
        yield sb
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        for sid in sb.existing():
            sb.drop(sid)
        with sb.admin.connect() as c:
            from sqlalchemy import text
            c.execute(text('ALTER DATABASE "%s" WITH IS_TEMPLATE false ALLOW_CONNECTIONS true' % TEMPLATE))
            c.execute(text('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % TEMPLATE))
        sb.admin.dispose()


def test_each_visitor_has_a_private_copy(sandbox_server):
    sb = sandbox_server
    before = set(sb.existing())
    a, b = Visitor(), Visitor()
    assert a.call("/")[0] == 200
    assert set(sb.existing()) == before  # a page alone creates no copy
    products = a.json("/api/products")
    assert len(products) == 15
    first = products[0]
    a.json(f"/api/product/{first['id']}/identity", method="PUT", body={"name": "Renamed by A", "cpo_name": ""})
    assert a.json("/api/products")[0]["name"] == "Renamed by A"
    assert b.json("/api/products")[0]["name"] == first["name"]
    assert len(set(sb.existing()) - before) == 2


def test_new_copies_per_address_are_limited(sandbox_server):
    # the module's server allows 3 new copies an hour per address; the test above used 2
    assert Visitor().call("/api/products")[0] == 200
    status, body = Visitor().call("/api/products")
    assert status == 429 and b"Too many" in body


def test_sweep_drops_idle_copies(sandbox_server):
    sb = Sandboxes(settings.test_database_url, template=TEMPLATE, prefix=PREFIX, idle_seconds=0)
    time.sleep(0.01)
    sb.sweep()  # first sight of each copy counts as use now
    time.sleep(0.01)
    assert sb.sweep() and sb.existing() == []
    sb.admin.dispose()


def test_refused_visitors_leave_no_state_and_recent_copies_stay(sandbox_server):
    from app.sandbox import DemoFull, TooManySandboxes
    sb = Sandboxes(settings.test_database_url, template=TEMPLATE, prefix=PREFIX,
                   max_sandboxes=1, per_ip_hour=1, total_hour=100)
    try:
        for sid in sb.existing():
            sb.drop(sid)
        a = Sandboxes.new_id()
        sb.engine(a, "1.1.1.1")
        with pytest.raises(TooManySandboxes):
            sb.engine(Sandboxes.new_id(), "1.1.1.1")
        b = Sandboxes.new_id()
        with pytest.raises(DemoFull):  # the one slot is a copy in recent use: it is kept
            sb.engine(b, "2.2.2.2")
        assert sb.existing() == [a]
        assert set(sb.seen) == {a} and set(sb.locks) == {a}
        sb.total = 1
        sb.max = 10
        with pytest.raises(DemoFull):  # one new copy an hour overall
            sb.engine(Sandboxes.new_id(), "3.3.3.3")
        assert set(sb.starts) == {"1.1.1.1"}
    finally:
        for sid in sb.existing():
            sb.drop(sid)
        for e in sb.engines.values():
            e.dispose()
        sb.admin.dispose()


def test_cookie_ids_are_checked():
    assert Sandboxes.valid("0123456789abcdef")
    for bad in ("", None, "0123456789ABCDEF", 'x"; DROP DATABASE goalz; --', "0123456789abcde"):
        assert not Sandboxes.valid(bad)
