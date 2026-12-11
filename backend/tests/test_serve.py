"""`./goalz serve`: settings lookup and the private PostgreSQL it starts."""

import shutil
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

import serve

SCRATCH = Path(serve.HERE) / ".pytest_cache" / "pg_serve_test"


def test_configured_url_prefers_the_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x@h/db")
    assert serve.configured_url() == "postgresql+psycopg://x@h/db"


def test_configured_url_reads_dotenv(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    folder = SCRATCH.parent / "dotenv"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".env").write_text('OTHER=1\nDATABASE_URL="postgresql+psycopg://a@b/c"\n')
    monkeypatch.setattr(serve, "HERE", folder)
    try:
        assert serve.configured_url() == "postgresql+psycopg://a@b/c"
        (folder / ".env").write_text("OTHER=1\n")
        assert serve.configured_url() is None
    finally:
        shutil.rmtree(folder)


def test_free_port_skips_a_busy_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = s.getsockname()[1]
        assert serve.free_port(busy) != busy


@pytest.mark.skipif(serve.find_pg_bin() is None, reason="PostgreSQL binaries not installed")
def test_private_postgres_starts_creates_the_database_and_stops():
    shutil.rmtree(SCRATCH, ignore_errors=True)
    pg = serve.PrivatePostgres(serve.find_pg_bin(), SCRATCH)
    try:
        url = pg.start()
        assert pg.started_here and pg.port
        # password auth, not trust: the password is in the URL and in an owner-only file
        password = pg.password_file.read_text().strip()
        assert len(password) >= 32 and f":{password}@" in url
        assert pg.password_file.stat().st_mode & 0o077 == 0
        no_password = url.replace(f":{password}@", "@")
        with pytest.raises(Exception):
            create_engine(no_password).connect()
        serve.ensure_database(url)
        serve.ensure_database(url)  # second call: database exists, nothing to do
        with create_engine(url).connect() as c:
            assert c.execute(text("select current_database()")).scalar() == serve.DB_NAME
        # a second start reuses the running cluster
        again = serve.PrivatePostgres(serve.find_pg_bin(), SCRATCH)
        assert again.start() == url and not again.started_here
    finally:
        pg.stop()
        assert pg.running_port() is None
        shutil.rmtree(SCRATCH, ignore_errors=True)
        pg.password_file.unlink(missing_ok=True)
