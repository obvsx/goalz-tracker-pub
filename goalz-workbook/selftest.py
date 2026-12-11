"""Run first on a new machine: python3 selftest.py

Builds the examples in a temporary folder, runs every script once (probe, dump, driver dry run
with the known answers, append, check, render, score) and prints PASS or FAIL per step.
Uses only the standard library; touches nothing outside the temporary folder.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import sys
import tempfile
import traceback
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

results = []


HAVE_KNOWN = os.path.isdir(os.path.join(HERE, "known", "sources"))
HAVE_EXAMPLES = os.path.exists(os.path.join(HERE, "examples", "build.py"))


def step(name, needs_known=False, needs_examples=False):
    def deco(fn):
        if needs_known and not HAVE_KNOWN:
            results.append((name, None, "known/ not present (a copied skill folder without the trial set)"))
            return fn
        if needs_examples and not HAVE_EXAMPLES:
            results.append((name, None, "examples/ not present (the fictional demo below covers the same path)"))
            return fn
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                fn()
            results.append((name, True, ""))
        except Exception:
            results.append((name, False, traceback.format_exc(limit=3) + buf.getvalue()[-1500:]))
        return fn
    return deco


def split_sections(text: str) -> dict:
    return {m.group(1): m.group(0) for m in re.finditer(r"^\[([^\]]+)\]\n.*?(?=^\[|\Z)", text, re.S | re.M)}


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="goalz-selftest-")
    print("selftest in %s (Python %s)" % (tmp, sys.version.split()[0]))

    @step("python 3.9+")
    def _():
        assert sys.version_info >= (3, 9), sys.version

    @step("probe.py")
    def _():
        import probe
        probe.main()

    @step("scoring.py and stylesheet found")
    def _():
        from shared import goalz_css, load_scoring
        S = load_scoring()
        assert hasattr(S, "grade") and hasattr(S, "attainment")
        assert "--paper" in goalz_css()

    @step("demo portfolio (fictional products: new workbook, append, check, pages)")
    def _():
        import datetime as dt
        import goalz
        import render
        from check import run_checks
        from demo import build_demo
        from workbook import Workbook
        folder = os.path.join(tmp, "demo")
        paths = build_demo(folder)
        assert goalz.cmd_portfolio(folder, dt.date(2026, 10, 20)) == 0
        assert os.path.exists(os.path.join(folder, "goalz.html")), "goalz.html (every page as a tab) not written"
        for name in os.listdir(folder):
            if name.endswith(".html"):
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                assert text.startswith('<meta charset="utf-8">'), name
                assert not re.search(r'(src|href)="https?://', text), "page must not load anything from the network"
        for p in paths:
            bad = run_checks(Workbook.load(p), os.path.join(folder, "sources"), base_dir=folder)
            assert not bad, bad
        d = render.score_period(Workbook.load(os.path.join(folder, "Доставка_2026.xlsx")), "F1", "Q1")
        assert abs(float(d["final"]) * 100 - 100.6175) < 0.01, d["final"]

    @step("examples build (new workbook, append, issues, check, render)", needs_examples=True)
    def _():
        sys.path.insert(0, os.path.join(HERE, "examples"))
        import build
        assert build.build(tmp) == 0, "an append failed"
        for f in ("Kino_compare_P1_P2.html", "Kino_facts_F1.html", "Avto_facts_F1.html"):
            p = os.path.join(tmp, f)
            text = open(p, encoding="utf-8").read()
            assert text.startswith('<meta charset="utf-8">'), f
            assert not re.search(r'(src|href)="https?://', text), "page must not load anything from the network"

    @step("facts scoring (Avto F1 = 96.63, grade C)", needs_examples=True)
    def _():
        import render
        from workbook import Workbook
        d = render.score_period(Workbook.load(os.path.join(tmp, "Avto_2026.xlsx")), "F1", "Q1")
        assert abs(float(d["final"]) * 100 - 96.6335) < 0.01, d["final"]
        assert d["grade"] == "C"

    @step("dump.py on the known sources (xlsx)", needs_known=True)
    def _():
        import dump
        for src in os.listdir(os.path.join(HERE, "known", "sources")):
            parts = dump.chunks(dump.source_blocks(os.path.join(HERE, "known", "sources", src)))
            assert parts and "›" in parts[0]

    @step("driver dry run with known answers (start → submit → finish)", needs_known=True)
    def _():
        import goalz
        wb = os.path.join(tmp, "dry", "Kino_2026.xlsx")
        import json
        names = json.load(open(os.path.join(HERE, "known", "sources.json"), encoding="utf-8"))
        src = os.path.join(HERE, "known", "sources", names["plan_form"])
        assert goalz.main(["start", wb, src, "--plan"]) == 0
        secs = split_sections(open(os.path.join(HERE, "known", "answers", "kino_P1.csv"), encoding="utf-8").read())
        parts = [secs["Iterations"] + secs["Settings"], secs["Items"] + secs["Plan"]]
        st = goalz.load_state(wb)
        assert st["chunks"] == 1, st["chunks"]
        for i, text in enumerate(parts):
            p = os.path.join(tmp, "part%d.csv" % i)
            open(p, "w", encoding="utf-8").write(text)
            assert goalz.main(["submit", wb, p]) == 0
        assert goalz.main(["finish", wb]) == 0
        from check import run_checks
        from workbook import Workbook
        bad = [f for f in run_checks(Workbook.load(wb), os.path.join(tmp, "dry", "sources")) if f.rule.startswith("value_")]
        assert not bad, bad

    @step("score.py: known answers score 100%", needs_known=True)
    def _():
        import score
        from workbook import Workbook
        w = Workbook.load(os.path.join(tmp, "dry", "Kino_2026.xlsx"))
        res = score.score(score.model_rows(w, "P1"), score.answer_rows(os.path.join(HERE, "known", "answers", "kino_P1.csv")))
        wrong = sum(v[0] for r in res.values() for v in r["fields"].values())
        assert wrong == 0 and all(r["missing"] == 0 and r["extra"] == 0 for r in res.values()), score.report(res, True)

    @step("append rejects a broken file and leaves the workbook unchanged")
    def _():
        from append import append
        wb = os.path.join(tmp, "demo", "Доставка_2026.xlsx")
        before = open(wb, "rb").read()
        errs = append(wb, "[Iterations]\niteration_id,type,scope,form,origin,signed\nP9,plan,FY,deck,harness,maybe\n")
        assert errs and open(wb, "rb").read() == before

    ok = all(r[1] is not False for r in results)
    for name, passed, info in results:
        print("%s  %s" % ({True: "PASS", False: "FAIL", None: "SKIP"}[passed], name))
        if passed is None:
            print("      " + info)
        elif not passed:
            print("      " + info.replace("\n", "\n      "))
    print("\nSELFTEST %s" % ("PASSED" if ok else "FAILED"))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
