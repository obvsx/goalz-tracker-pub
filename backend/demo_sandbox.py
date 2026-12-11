"""Build the live demo's template database (app/sandbox.py copies it for every visitor).

    python demo_sandbox.py prepare     # (re)build the template: tables + the demo seed
    python demo_sandbox.py sweep       # drop the visitor copies idle for longer than the limit
    python demo_sandbox.py drop-all    # drop every visitor copy (e.g. after rebuilding the template)

Uses DATABASE_URL (the control database; its role needs CREATEDB) and the GOALZ_SANDBOX_*
settings described in app/sandbox.py.
"""
from __future__ import annotations

import sys

from sqlalchemy import create_engine, text

import seed
from app.db import Base
from app.sandbox import Sandboxes, sandboxes
import app.models  # noqa: F401  (register the tables)


def prepare(sb: Sandboxes) -> None:
    t = sb.template
    with sb.admin.connect() as c:
        exists = c.execute(text("SELECT 1 FROM pg_database WHERE datname = :t"), {"t": t}).first()
        if exists:
            c.execute(text('ALTER DATABASE "%s" WITH IS_TEMPLATE false ALLOW_CONNECTIONS true' % t))
            c.execute(text('DROP DATABASE "%s" WITH (FORCE)' % t))
        c.execute(text('CREATE DATABASE "%s"' % t))
    eng = create_engine(sb.url.set(database=t))
    try:
        Base.metadata.create_all(eng)
        seed.run(eng)
    finally:
        eng.dispose()
    with sb.admin.connect() as c:
        # A template nobody connects to: CREATE DATABASE ... TEMPLATE needs it idle.
        c.execute(text('ALTER DATABASE "%s" WITH IS_TEMPLATE true ALLOW_CONNECTIONS false' % t))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    sb = sandboxes()
    if argv == ["prepare"]:
        prepare(sb)
        print("template %s ready" % sb.template)
    elif argv == ["sweep"]:
        print("dropped %d idle copies" % len(sb.sweep()))
    elif argv == ["drop-all"]:
        ids = sb.existing()
        for sid in ids:
            sb.drop(sid)
        print("dropped %d copies" % len(ids))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
