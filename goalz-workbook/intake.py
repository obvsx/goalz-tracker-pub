"""The guided intake: what a new goals or results file is, and where it goes. Pure decisions, no writes.

    python3 goalz.py status <folder|workbook> --source <file> [--plan|--facts] [--product NAME] [--year YYYY]

prints `intake(...)` as JSON. The skill shows the proposals to the person to confirm or correct
(it never asks open questions it can answer from the file), then runs `goalz.py start`.

What it reads from the file (each value with the dump reference it came from):
  title, organisation, reporting period, year, goals-or-results guess, signed-or-draft guess.
What it decides from the folder:
  the workbook <Product>_<Year>.xlsx, whether it is new or gets the next version (P2, F1 …),
  the same file already imported (same content, any workbook here), other years of the product,
  workbook names that resemble the product (a typo, another alphabet), and one plain message
  saying which of these it is. A new workbook is never created without that message.
"""
from __future__ import annotations

import difflib
import hashlib
import os
import re

from pages.common import WB_NAME, folder_workbooks

YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
PERIOD_LABELS = ("отчетный период", "отчётный период", "период", "reporting period", "period")
ORG_LABELS = ("организация", "наименование дзо", "компания", "organisation", "organization", "company")
FACT_WORDS = ("факт", "fact", "результат", "result", "исполнени", "выполнени")
PLAN_WORDS = ("цел", "goal", "план", "plan", "карта", "форма", "form", "okr", "kpi")
SIGNED_WORDS = ("утвержд", "согласовано", "подписан", "approved", "signed")
DRAFT_WORDS = ("проект", "черновик", "draft")
# words in a file name that are not the product's name
NOISE = re.compile(r"(?i)^(цели|цель|goals?|plan|план|факт|facts?|results?|результаты?|итоги|форма\d*|form\d*|"
                   r"q[1-4]|кв\d?|[1-4]кв|20\d\d|v\d+|версия|final|draft|черновик|проект|итог|копия|copy|"
                   r"\d+)$")

_LAT = dict(zip("абвгдеёзийклмнопрстуфхцыэ", "abvgdeeziiklmnoprstufhcye"))
_LAT.update({"ж": "zh", "ч": "ch", "ш": "sh", "щ": "sch", "ю": "yu", "я": "ya", "ь": "", "ъ": ""})


def latin(name: str) -> str:
    """A name in plain lower-case Latin letters, so Авто and Avto compare equal."""
    s = "".join(_LAT.get(c, c) for c in name.casefold())
    return re.sub(r"[^a-z0-9]", "", s)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def _cells(line: str):
    """'file › sheet › 6: B=Отчетный период | D=2026 год' → (ref, ['Отчетный период', '2026 год'])."""
    ref, _sep, rest = line.partition(": ")
    vals = [c.split("=", 1)[1].strip() for c in rest.split(" | ") if "=" in c]
    return ref, [v for v in vals if v]


def _found(value, ref):
    return {"value": value, "from": ref} if value else None


def read_source(path: str, max_lines: int = 40) -> dict:
    """The facts the skill proposes for confirmation, read from the first lines of every sheet."""
    import dump
    out = {"title": None, "organisation": None, "period": None, "year": None,
           "kind_guess": None, "signed_guess": None, "sheets": []}
    try:
        blocks = dump.source_blocks(path)
    except (SystemExit, Exception) as e:  # noqa: BLE001 - an unreadable file is reported, not raised
        out["error"] = "cannot read %s: %s" % (os.path.basename(path), e)
        return out
    words = os.path.basename(path).casefold()
    for name, lines in blocks:
        out["sheets"].append(name.lstrip("= ").split(" › ")[-1])
        words += " " + name.casefold()
        for line in lines[:max_lines]:
            ref, vals = _cells(line)
            words += " " + " ".join(vals).casefold()
            if not vals:
                continue
            if out["title"] is None and len(vals) == 1 and len(vals[0]) > 12:
                out["title"] = _found(vals[0].replace(" ⏎ ", " ")[:160], ref)
            label = vals[0].casefold().rstrip(":")
            # a "label | value" line (a header row has many cells and is skipped)
            if len(vals) == 2 and out["period"] is None and label in PERIOD_LABELS:
                out["period"] = _found(vals[1], ref)
            if len(vals) == 2 and out["organisation"] is None and label in ORG_LABELS:
                out["organisation"] = _found(vals[1], ref)
    for src in (out["period"], out["title"]):
        m = src and YEAR.search(src["value"])
        if m:
            out["year"] = _found(m.group(1), src["from"])
            break
    if out["year"] is None:
        m = YEAR.search(os.path.basename(path)) or YEAR.search(" ".join(out["sheets"]))
        if m:
            out["year"] = _found(m.group(1), os.path.basename(path))
    fact = sum(words.count(w) for w in FACT_WORDS)
    plan = sum(words.count(w) for w in PLAN_WORDS)
    name = os.path.basename(path).casefold()
    if any(w in name for w in ("факт", "fact", "result", "результ")):
        out["kind_guess"] = "facts"
    elif any(w in name for w in ("цел", "goal", "plan", "план")):
        out["kind_guess"] = "plan"
    else:
        out["kind_guess"] = "facts" if fact > plan else "plan"
    if any(w in words for w in SIGNED_WORDS):
        out["signed_guess"] = "signed"
    elif any(w in words for w in DRAFT_WORDS):
        out["signed_guess"] = "draft"
    return out


def product_from_name(path: str) -> str | None:
    """'Доставка_цели_2026.xlsx' → 'Доставка'; None when the name is only noise ('goals_v2.xlsx')."""
    stem = os.path.splitext(os.path.basename(path))[0]
    parts = [p for p in re.split(r"[\s_\-.()]+", stem) if p and not NOISE.match(p)]
    return " ".join(parts) if parts else None


def _imported(folder: str, digest: str) -> list:
    """Iterations (in any workbook of the folder) whose kept source has this exact content."""
    out = []
    if not os.path.isdir(folder):
        return out
    src_dir = os.path.join(folder, "sources")
    for product, year, path in folder_workbooks(folder):
        try:
            from workbook import Workbook
            its = Workbook.load(path).iterations()
        except Exception:  # noqa: BLE001 - a broken workbook is reported by status, not here
            continue
        for it in its:
            f = os.path.join(src_dir, it.get("source_file") or "")
            if it.get("source_file") and os.path.isfile(f) and sha256(f) == digest:
                out.append({"workbook": os.path.basename(path), "iteration_id": it["iteration_id"], "type": it["type"]})
    return out


def _versions(path: str) -> list:
    from workbook import Workbook
    try:
        return [it["iteration_id"] for it in Workbook.load(path).iterations()]
    except Exception:  # noqa: BLE001
        return []


def similar(product: str, books: list) -> list:
    """Workbooks whose product name resembles `product` but is not it (typo, case, other alphabet)."""
    out = []
    want = latin(product)
    for p, y, path in books:
        if p == product:
            continue
        have = latin(p)
        ratio = difflib.SequenceMatcher(None, want, have).ratio() if want and have else 0
        if p.casefold() == product.casefold() or have == want or ratio >= 0.75 \
                or (min(len(want), len(have)) >= 4 and (want in have or have in want)):
            out.append({"workbook": os.path.basename(path), "product": p, "year": y,
                        "why": "same name in other letters" if have == want else "similar name"})
    return out


def intake(folder: str, source: str, kind: str | None = None, product: str | None = None,
           year: int | None = None) -> dict:
    """Everything the guided start needs, as plain data. `kind` is plan | facts (None = guess)."""
    kind = "facts" if kind == "fact" else kind
    folder = os.path.abspath(folder)
    found = read_source(source)
    books = [b for b in (folder_workbooks(folder) if os.path.isdir(folder) else [])
             if os.path.abspath(b[2]) != os.path.abspath(source)]  # a source named like a workbook is not one
    proposed = {
        "product": product or product_from_name(source) or (found["organisation"] or {}).get("value"),
        "product_from": "given" if product else ("file name" if product_from_name(source) else
                                                 ("organisation" if found["organisation"] else None)),
        "year": year or (int(found["year"]["value"]) if found["year"] else None),
        "kind": kind or found["kind_guess"],
        "kind_from": "given" if kind else "guess from the file",
        "signed": found["signed_guess"] or "ask",
    }
    out = {"source": os.path.basename(source), "folder": folder, "read_from_file": found, "proposed": proposed,
           "workbooks_here": [{"workbook": os.path.basename(p), "product": pr, "year": y, "versions": _versions(p)}
                              for pr, y, p in books]}
    digest = sha256(source)
    out["already_imported"] = _imported(folder, digest)
    pr, yr = proposed["product"], proposed["year"]
    ask = [k for k, v in (("product", pr), ("year", yr)) if not v]
    out["same_product_other_years"] = [os.path.basename(p) for q, y, p in books if pr and q == pr and y != yr]
    out["similar_names"] = similar(pr, books) if pr else []
    target = "%s_%s.xlsx" % (pr, yr) if not ask else None
    out["workbook"] = target
    exists = bool(target) and os.path.exists(os.path.join(folder, target))
    vers = _versions(os.path.join(folder, target)) if exists else []
    plans = [v for v in vers if v.startswith("P")]
    nums = lambda pre: max([int(v[1:]) for v in vers if v.startswith(pre) and v[1:].isdigit()] or [0]) + 1
    out["next_version"] = ("P%d" % nums("P")) if proposed["kind"] == "plan" else ("F%d" % nums("F"))
    if out["already_imported"]:
        hit = out["already_imported"][0]
        out["action"] = "already_imported"
        out["message"] = ("%s is already in %s as %s (identical content): there is nothing new to add."
                          % (out["source"], hit["workbook"], hit["iteration_id"]))
    elif ask:
        out["action"] = "ask"
        out["message"] = "I could not read the %s from the file: please tell me." % " and the ".join(ask)
    elif exists:
        out["action"] = "new_version"
        if proposed["kind"] != "plan" and not plans:
            out["action"] = "needs_goals_first"
            out["message"] = ("%s exists but has no goals yet: results need the goals first. "
                              "Hand me the goals file for %s %s first." % (target, pr, yr))
        else:
            out["message"] = "%s exists (%s); this file becomes %s." % (
                target, ", ".join(vers) or "empty", out["next_version"])
    else:
        out["action"] = "new_workbook"
        if proposed["kind"] != "plan":
            out["action"] = "needs_goals_first"
            out["message"] = ("There is no workbook for %s %s in this folder yet, and results need the goals "
                              "first. Hand me the goals file for %s %s first." % (pr, yr, pr, yr))
        else:
            out["message"] = ("There is no workbook for %s %s in this folder yet — I will create a new file %s."
                              % (pr, yr, target))
    if out["similar_names"] and out["action"] in ("new_workbook", "needs_goals_first"):
        out["confirm_first"] = ("A workbook with a similar name is here: %s. Is it the same product? If yes, use "
                                "its name; if not, confirm the new name %s." % (
                                    ", ".join(s["workbook"] for s in out["similar_names"]), pr))
    elif out["same_product_other_years"] and out["action"] == "new_workbook":
        out["confirm_first"] = ("%s has a workbook for another year (%s); this file starts %s. Confirm the year %s."
                                % (pr, ", ".join(out["same_product_other_years"]), target, yr))
    if proposed["kind"] == "plan" and out["action"] == "new_version" and plans:
        out["later_version_of"] = plans[-1]
    return out


def workbook_target(wb_path: str):
    """(product, year) from a workbook path, or None when the name is not <Product>_<Year>.xlsx."""
    m = WB_NAME.match(os.path.basename(wb_path))
    return (m.group(1), int(m.group(2))) if m else None
