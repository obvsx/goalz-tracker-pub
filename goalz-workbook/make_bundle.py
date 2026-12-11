"""Build the maintainer bundle (kit + known answers + tests): python3 make_bundle.py [--out DIR]

`python3 make_bundle.py --sync-vendor` only refreshes vendor/ (scoring.py and styles.css copied
from the repo, used when the kit folder is copied out of the repo as a skill).

Writes goalz-workbook-<date>.zip with the scripts, spec, skills, view styles (Goalz-tracker's
styles.css copied in), a copy of backend/app/scoring.py, the examples, the known-answers
set and the tests. Then unzips it into an empty temporary folder and runs selftest.py there
with the same Python, so a bundle that does not work on its own is never produced.
"""
from __future__ import annotations

import datetime as _dt
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPTS = ["xlsx.py", "schema.py", "workbook.py", "iterfile.py", "new_workbook.py", "append.py", "check.py",
           "render.py", "shared.py", "fieldtext.py", "probe.py", "dump.py", "goalz.py", "score.py", "trial.py",
           "selftest.py", "split_export.py", "README.md", "SKILL.md", "LICENSE", "changes.py", "readiness.py", "snapshot.py",
           "export.py", "upgrade.py", "demo.py", "cellref.py", "weights.py"]
DIRS = ["spec", "skills", "examples", "known", "tests", "pages", "vendor"]
SKIP_EXT = (".xlsx.draft.csv", ".pyc", ".html", ".DS_Store")
SKIP_NAMES = {"make_known.py", "__pycache__", "work", "sources_real"}


def _files():
    for f in SCRIPTS:
        if os.path.exists(os.path.join(HERE, f)):  # trial.py is maintainer-only
            yield os.path.join(HERE, f), f
    for d in DIRS:
        for root, dirs, files in os.walk(os.path.join(HERE, d)):
            dirs[:] = [x for x in dirs if x not in SKIP_NAMES]
            for f in files:
                if f in SKIP_NAMES or f.endswith(SKIP_EXT):
                    continue
                if d == "examples" and f.endswith(".xlsx"):
                    continue  # rebuilt by examples/build.py
                full = os.path.join(root, f)
                yield full, os.path.relpath(full, HERE)
    yield os.path.join(HERE, "views", "workbook.css"), "views/workbook.css"
    yield os.path.join(HERE, "views", "pages.css"), "views/pages.css"
    yield os.path.join(HERE, "views", "changes.css"), "views/changes.css"
    yield os.path.join(REPO, "frontend", "styles.css"), "views/styles.css"
    yield os.path.join(REPO, "backend", "app", "scoring.py"), "scoring.py"


def build(out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    name = "goalz-workbook-%s" % _dt.date.today().isoformat()
    path = os.path.join(out_dir, name + ".zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for full, arc in _files():
            z.write(full, "%s/%s" % (name, arc))
    return path


def verify(zip_path: str) -> bool:
    tmp = tempfile.mkdtemp(prefix="goalz-bundle-")
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp)
        root = os.path.join(tmp, os.listdir(tmp)[0])
        r = subprocess.run([sys.executable, "-I", "selftest.py"], cwd=root, capture_output=True, text=True)
        print(r.stdout[-3000:] + r.stderr[-2000:])
        return r.returncode == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def sync_vendor() -> list:
    """Copy the repo's scoring.py and styles.css into vendor/ (the copy a copied skill folder uses)."""
    os.makedirs(os.path.join(HERE, "vendor"), exist_ok=True)
    done = []
    for src, name in ((os.path.join(REPO, "backend", "app", "scoring.py"), "scoring.py"),
                      (os.path.join(REPO, "frontend", "styles.css"), "styles.css")):
        dst = os.path.join(HERE, "vendor", name)
        shutil.copyfile(src, dst)
        done.append(dst)
    return done


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--sync-vendor" in argv:
        for p in sync_vendor():
            print("updated %s" % p)
        return 0
    out = os.path.join(HERE, "dist")
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    path = build(out)
    print("built %s" % path)
    ok = verify(path)
    print("bundle %s" % ("VERIFIED" if ok else "FAILED VERIFICATION"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
