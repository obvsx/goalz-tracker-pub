"""Files shared with Goalz-tracker: scoring.py and the dashboard stylesheet.

There is only ever one scoring engine: `backend/app/scoring.py` of the Goalz-tracker repo. The kit
finds it in this order:
1. the repo checkout around the kit (symlinks resolved, so a linked skill folder still finds it);
2. next to the scripts (the older bundle layout: `scoring.py`, `views/styles.css`);
3. `vendor/` inside the kit: a byte-identical copy, so a copied skill folder works on its own.
   `tests/test_review_fixes.py` fails when the copy differs from the repo; refresh it with
   `python3 make_bundle.py --sync-vendor`.
"""
from __future__ import annotations

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
VENDOR = os.path.join(HERE, "vendor")

REPO_SCORING = os.path.join(REPO, "backend", "app", "scoring.py")
REPO_CSS = os.path.join(REPO, "frontend", "styles.css")


def _first(*paths) -> str:
    for p in paths:
        if os.path.exists(p):
            return p
    return paths[-1]


def scoring_path() -> str:
    return _first(REPO_SCORING, os.path.join(HERE, "scoring.py"), os.path.join(VENDOR, "scoring.py"))


def css_path() -> str:
    return _first(REPO_CSS, os.path.join(HERE, "views", "styles.css"), os.path.join(VENDOR, "styles.css"))


def load_scoring():
    if "goalz_scoring" in sys.modules:
        return sys.modules["goalz_scoring"]
    spec = importlib.util.spec_from_file_location("goalz_scoring", scoring_path())
    mod = importlib.util.module_from_spec(spec)
    sys.modules["goalz_scoring"] = mod
    spec.loader.exec_module(mod)
    return mod


def goalz_css() -> str:
    with open(css_path(), encoding="utf-8") as f:
        return f.read()
