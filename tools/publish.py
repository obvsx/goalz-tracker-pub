"""Build the public copy of the repo and check that nothing private is in it.

    backend/.venv/bin/python tools/publish.py scan <path>...       # files, folders or zips
    backend/.venv/bin/python tools/publish.py tree <out-folder>    # public copy of the tracked files

`tree` copies the tracked files (git ls-files) minus the paths in tools/private/publish-exclude.txt
into an empty <out-folder>, then scans it. `scan` looks for the words in
tools/private/forbidden-words.txt (case-insensitive) inside every file, inside every zip, and in
file names. Both exit 1 on any hit. tools/private/ is never published, so the public copy has
neither list: these commands are run from the private repo only.
"""
from __future__ import annotations

import fnmatch
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PRIVATE = REPO / "tools" / "private"


def _lines(path: Path) -> list[str]:
    if not path.exists():
        raise SystemExit("missing %s (the private lists live in the private repo only)" % path)
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")]


def forbidden_words() -> list[str]:
    return _lines(PRIVATE / "forbidden-words.txt")


def excluded(rel: str, patterns: list[str]) -> bool:
    for p in patterns:
        if p.endswith("/"):
            if rel.startswith(p) or rel + "/" == p:
                return True
        elif fnmatch.fnmatch(rel, p):
            return True
    return False


def _hits(name: str, data: bytes, words: list[str]) -> list[str]:
    text = (name + "\n" + data.decode("utf-8", "ignore")).casefold()
    return [w for w in words if w.casefold() in text]


def _scan_bytes(label: str, data: bytes, words: list[str], out: list) -> None:
    found = _hits(label, data, words)
    if found:
        out.append("%s: %s" % (label, ", ".join(found)))
    if data[:2] == b"PK":  # a zip: xlsx, docx or a download
        import io
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in z.namelist():
                    _scan_bytes("%s › %s" % (label, n), z.read(n), words, out)
        except zipfile.BadZipFile:
            pass


def scan(paths: list[Path], words: list[str] | None = None) -> list[str]:
    """Every hit as 'path: word, word'; [] when clean."""
    words = forbidden_words() if words is None else words
    out: list[str] = []
    for root in paths:
        files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
        for f in files:
            label = str(f.relative_to(root.parent)) if root.is_dir() else str(f)
            _scan_bytes(label, f.read_bytes(), words, out)
    return out


def public_files() -> list[str]:
    patterns = _lines(PRIVATE / "publish-exclude.txt")
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, check=True,
                             capture_output=True).stdout.decode("utf-8").split("\0")
    return [f for f in tracked if f and not excluded(f, patterns) and (REPO / f).exists()]


def build_tree(out: Path) -> list[str]:
    if out.exists() and any(out.iterdir()):
        raise SystemExit("%s is not empty" % out)
    out.mkdir(parents=True, exist_ok=True)
    for rel in public_files():
        src, dst = REPO / rel, out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink():
            continue  # links point into the private layout; the public copy has none
        shutil.copy2(src, dst)
    return scan([out])


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] not in ("scan", "tree"):
        print(__doc__)
        return 2
    hits = build_tree(Path(argv[1]).resolve()) if argv[0] == "tree" else scan([Path(a).resolve() for a in argv[1:]])
    for h in hits:
        print("PRIVATE: " + h)
    print("clean" if not hits else "%d hit(s)" % len(hits))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
