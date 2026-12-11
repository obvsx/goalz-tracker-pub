"""Export the approved goals for the web app: python3 export.py <workbook> [--draft] [--out DIR]

Writes <Product>_<Year>.snapshot.json (format: spec/snapshot.md) next to the workbook, or into DIR.
Only the latest signed version goes out. With no signed full-year goals it refuses (exit 2);
--draft exports the latest version instead, marked as a draft.

Exit codes: 0 written · 1 unreadable workbook · 2 not approved (nothing written).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from snapshot import NotApproved, build_snapshot, draft_periods  # noqa: E402


def snapshot_name(snap: dict) -> str:
    return "%s_%s.snapshot.json" % (snap.get("product") or "Product", snap.get("year") or "")


def dumps(snap: dict) -> str:
    return json.dumps(snap, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _rel(path: str) -> str:
    r = os.path.relpath(path)
    return r if not r.startswith("..") else os.path.basename(path)


def export(wb_path: str, *, draft: bool = False, out_dir: str | None = None, now: str | None = None):
    """(exit code, message). Writes the file only on success."""
    from workbook import Workbook
    try:
        wb = Workbook.load(wb_path)
    except Exception as e:  # noqa: BLE001 - any read error is "unreadable"
        return 1, "cannot read %s: %s" % (wb_path, e)
    now = now or _dt.datetime.now().replace(microsecond=0).isoformat()
    try:
        snap = build_snapshot(wb, allow_draft=draft, now=now)
    except NotApproved as e:
        return 2, str(e)
    out_dir = out_dir or os.path.dirname(os.path.abspath(wb_path))
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, snapshot_name(snap))
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(snap))
    drafts = draft_periods(snap)
    state = "approved" if not drafts else "DRAFT (%s unsigned)" % ", ".join(drafts)
    return 0, "wrote %s · %s" % (_rel(path), state)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    draft = "--draft" in argv
    argv = [a for a in argv if a != "--draft"]
    out_dir = None
    if "--out" in argv:
        i = argv.index("--out")
        if i + 1 >= len(argv):
            print(__doc__)
            return 2
        out_dir = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) != 1:
        print(__doc__)
        return 2
    if not os.path.exists(argv[0]):
        print("no workbook: %s" % argv[0], file=sys.stderr)
        return 1
    code, msg = export(argv[0], draft=draft, out_dir=out_dir)
    print(msg, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main())
