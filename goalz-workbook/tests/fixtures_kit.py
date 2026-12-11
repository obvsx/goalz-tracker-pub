"""Minimal fictional workbooks for the page tests (built in temp folders, never committed)."""
from __future__ import annotations

import os
import shutil
import tempfile

import helpers  # noqa: F401  (puts the kit folder on sys.path)
from demo import chain_workbook, ok, same, single_workbook  # noqa: F401  (the builders live in the kit's demo)


def _browser_available() -> bool:
    """Browser tests run only where Playwright *and* a matching Chromium are installed (dev machines);
    elsewhere (the bundle, plain python3) they are skipped."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


HAVE_BROWSER = _browser_available()


class Folder:
    """A temp folder for page tests."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="gwpages-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.dir, name)
