"""A goal workbook (`<Product>_<Year>.xlsx`, made by the goal-workbook kit) uploaded on the
Import page.

The app never reads the workbook itself and runs no AI: it asks the kit for the same
snapshot `goalz.py export` writes (the signed goals; `--draft` only when nothing is signed), in a separate Python process, and the
snapshot then takes the usual analyze → preview → apply path (so a draft still needs
the explicit tick). The kit folder is `goalz-workbook/` next to `backend/`, or
GOALZ_KIT_DIR.
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from io import BytesIO

KIT_SHEETS = {"About", "Iterations", "Items", "Plan"}
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TIMEOUT_S = 60


def kit_dir() -> str:
    return os.environ.get("GOALZ_KIT_DIR") or os.path.join(_REPO, "goalz-workbook")


def is_kit_workbook(payload: bytes) -> bool:
    """True when the xlsx has the kit's sheets (About, Iterations, Items, Plan)."""
    try:
        with zipfile.ZipFile(BytesIO(payload)) as z:
            xml = z.read("xl/workbook.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError, OSError):
        return False
    names = {n for n in re.findall(r'<sheet\b[^>]*\bname="([^"]+)"', xml)}
    return KIT_SHEETS <= names


def _safe_name(filename: str) -> str:
    base = os.path.basename(filename or "") or "workbook.xlsx"
    base = re.sub(r"[^\w.\- ]", "_", base, flags=re.UNICODE)
    return base if base.lower().endswith(".xlsx") else base + ".xlsx"


def snapshot_from_workbook(payload: bytes, filename: str) -> bytes:
    """The kit's export of the uploaded workbook, as snapshot JSON bytes.
    Raises ValueError with the kit's message when it cannot export."""
    script = os.path.join(kit_dir(), "export.py")
    if not os.path.exists(script):
        raise ValueError("The goal-workbook kit is not installed next to the app (%s)." % kit_dir())
    with tempfile.TemporaryDirectory(prefix="goalz-upload-") as tmp:
        wb = os.path.join(tmp, _safe_name(filename))
        with open(wb, "wb") as f:
            f.write(payload)
        # the signed goals first, as `goalz.py export` does; the latest draft only when
        # nothing is signed yet (the app then asks for the draft tick)
        for flags in ([], ["--draft"]):
            out = os.path.join(tmp, "out" + "".join(flags))
            try:
                r = subprocess.run([sys.executable, "-I", script, wb, *flags, "--out", out],
                                   cwd=tmp, capture_output=True, text=True, timeout=TIMEOUT_S)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("The goal workbook took too long to read.") from exc
            found = glob.glob(os.path.join(out, "*.snapshot.json"))
            if r.returncode == 0 and found:
                break
        if r.returncode != 0 or not found:
            msg = (r.stderr or r.stdout or "").strip().splitlines()
            raise ValueError("Could not read the goal workbook: %s" % (msg[-1] if msg else "no snapshot written"))
        with open(found[0], "rb") as f:
            return f.read()
