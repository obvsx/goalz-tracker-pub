"""Turn a source file, or a workbook iteration, into compact text for the model.

    python3 dump.py <source.xlsx|.pptx|.pdf|.txt> [--chunk N] [--max-chars C] [--out DIR]
    python3 dump.py --workbook <wb.xlsx> [--iteration P2]       previous plan, for matching
    python3 dump.py --workbook <wb.xlsx> --in-force Q1          plan in force, for facts

Every line starts with its `source` reference (file › sheet › row), which the
model copies into the `source` column. Empty cells are dropped. Errors such as
#REF! are printed as they are. Long sources are split into chunks.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xlsx import _col_letter, read_sheets_raw  # noqa: E402

MAX_CHARS = 60000  # ≈ 25k tokens of mixed Cyrillic text
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


# ---------------------------------------------------------------- sources → blocks

def xlsx_blocks(path: str) -> list:
    """[(section_title, [lines])], one section per sheet."""
    name = os.path.basename(path)
    out = []
    for sheet, state, cells in read_sheets_raw(path):
        title = "== %s › %s%s" % (name, sheet, " (hidden sheet)" if state != "visible" else "")
        rows = {}
        for (r, c), v in cells.items():
            rows.setdefault(r, []).append((c, v))
        lines = []
        for r in sorted(rows):
            parts = ["%s=%s" % (_col_letter(c), _one_line(v)) for c, v in sorted(rows[r])]
            lines.append("%s › %s › %d: %s" % (name, sheet, r + 1, " | ".join(parts)))
        out.append((title, lines))
    return out


def _one_line(v: str) -> str:
    v = v.replace("\r", "")
    return v.replace("\n", " ⏎ ") if "\n" in v else v


def pptx_blocks(path: str) -> list:
    name = os.path.basename(path)
    out = []
    with zipfile.ZipFile(path) as z:
        slides = sorted([n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                        key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
        order = _slide_order(z) or slides
        for i, part in enumerate(order, start=1):
            root = ET.fromstring(z.read(part))
            lines = []
            for t_i, tbl in enumerate(root.iter(A + "tbl"), start=1):
                for r_i, tr in enumerate(tbl.iter(A + "tr"), start=1):
                    cells = []
                    for c_i, tc in enumerate(tr.iter(A + "tc"), start=1):
                        txt = " ⏎ ".join("".join(t.text or "" for t in p.iter(A + "t")) for p in tc.iter(A + "p")).strip(" ⏎")
                        if txt:
                            cells.append("%d=%s" % (c_i, txt))
                    if cells:
                        lines.append("%s › slide %d › table %d row %d: %s" % (name, i, t_i, r_i, " | ".join(cells)))
            in_tables = {id(p) for tbl in root.iter(A + "tbl") for p in tbl.iter(A + "p")}
            n = 0
            for p in root.iter(A + "p"):
                if id(p) in in_tables:
                    continue
                txt = "".join(t.text or "" for t in p.iter(A + "t")).strip()
                if txt:
                    n += 1
                    lines.append("%s › slide %d › text %d: %s" % (name, i, n, txt))
            out.append(("== %s › slide %d" % (name, i), lines))
    return out


def _slide_order(z) -> list:
    try:
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
        rels = ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
    except KeyError:
        return []
    target = {r.get("Id"): "ppt/" + r.get("Target").lstrip("/").replace("../", "") for r in rels}
    ns_r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    out = []
    for sid in pres.iter("{http://schemas.openxmlformats.org/presentationml/2006/main}sldId"):
        t = target.get(sid.get(ns_r))
        if t and t in z.namelist():
            out.append(t)
    return out


def pdf_pages(path: str) -> list:
    from probe import pdf_path
    how = pdf_path()
    if how is None:
        raise SystemExit("no PDF text extractor on this machine (run probe.py). Ask for the xlsx/pptx, or a .txt export.")
    if how in ("pypdf", "PyPDF2"):
        mod = __import__(how)
        reader = mod.PdfReader(path)
        return [(p.extract_text() or "") for p in reader.pages]
    if how == "pdfplumber":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return [(p.extract_text() or "") for p in pdf.pages]
    out = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, check=True).stdout
    return out.split("\f")


def text_blocks(path: str, pages: list) -> list:
    name = os.path.basename(path)
    out = []
    for i, page in enumerate(pages, start=1):
        lines = []
        for j, ln in enumerate(page.splitlines(), start=1):
            if ln.strip():
                lines.append("%s › page %d › line %d: %s" % (name, i, j, re.sub(r"\s{3,}", "  |  ", ln.strip())))
        out.append(("== %s › page %d" % (name, i), lines))
    return out


def source_blocks(path: str) -> list:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        return xlsx_blocks(path)
    if ext == ".pptx":
        return pptx_blocks(path)
    if ext == ".pdf":
        return text_blocks(path, pdf_pages(path))
    if ext in (".txt", ".csv", ".md"):
        with open(path, encoding="utf-8", errors="replace") as f:
            return text_blocks(path, f.read().split("\f"))
    raise SystemExit("unsupported source type %s (xlsx, pptx, pdf, txt)" % ext)


# ---------------------------------------------------------------- chunking

_GOAL_START = re.compile(r": (?:[A-Z]+=)?(?:OKR-?\d|Objective|Цель|G\d)", re.I)


def chunks(blocks: list, max_chars: int = MAX_CHARS) -> list:
    """Split into chunks of at most max_chars, at row boundaries, preferring the start of a
    goal (a row whose first cell looks like OKR-n / Objective). A continuation repeats the
    section title and the section's first 3 lines (usually the header rows)."""
    out, cur = [], []

    def size():
        return sum(len(x) + 1 for x in cur)
    for title, lines in blocks:
        if cur and size() + len(title) + 200 > max_chars:
            out.append(cur)
            cur = []
        cur.append(title)
        if not lines:
            cur.append("(empty)")
        first = lines[:15]
        widest = max(first, key=lambda x: x.count(" | "), default=None)
        head = [x for x in (lines[:1] + ([widest] if widest and widest not in lines[:1] else []))]
        start = len(cur)  # first line of this section in cur
        for ln in lines:
            if size() + len(ln) + 1 > max_chars and len(cur) - start > 3:
                cut = None
                for k in range(len(cur) - 1, start + int((len(cur) - start) * 0.6), -1):
                    if _GOAL_START.search(cur[k]):
                        cut = k
                        break
                carry = cur[cut:] if cut else []
                out.append(cur[:cut] if cut else cur)
                cur = [title + " (continued)"] + ["(header) " + h for h in head]
                start = len(cur)
                cur += carry
            cur.append(ln)
    if cur:
        out.append(cur)
    return ["\n".join(c) + "\n" for c in out] or ["(empty source)\n"]


# ---------------------------------------------------------------- workbook dumps

def workbook_text(wb_path: str, iteration: str | None = None, in_force: str | None = None) -> str:
    from workbook import Workbook
    wb = Workbook.load(wb_path)
    lines = []
    if in_force:
        ref, rows = wb.plan_rows_in_force(in_force)
        lines.append("== plan in force for %s: %s%s%s" % (in_force, ref.fy or "-", (" + " + ref.quarter) if ref.quarter else "",
                                                          " (provisional: nothing signed)" if ref.provisional else ""))
        lines.append("item_id | kind | parent | system_id | name | unit | weight | target_value | target_text")
        for item_id, (it, p) in rows.items():
            lines.append(" | ".join([item_id, it["kind"], it.get("parent_id", ""), it.get("system_id", ""), it.get("name", ""),
                                     it.get("unit", ""), p.get("weight", ""), p.get("target_value", ""), p.get("target_text", "").replace("\n", " ⏎ ")]))
        return "\n".join(lines) + "\n"
    plans = [r["iteration_id"] for r in wb.plan_iterations()]
    it = iteration or (plans[-1] if plans else None)
    if not it:
        return "(no plan iteration yet: this will be P1)\n"
    ever = sorted({r["item_id"] for r in wb.rows("Items")})
    lines.append("== previous version %s (match new items to these IDs)" % it)
    lines.append("IDs ever used (never reuse for new items): %s" % " ".join(ever))
    lines.append("item_id | kind | parent | scope | system_id | name | unit | direction")
    plan = wb.plan(it)
    for r in wb.items(it):
        if r.get("change_kind") == "removed":
            continue
        lines.append(" | ".join([r["item_id"], r["kind"], r.get("parent_id", ""), r.get("scope", ""), r.get("system_id", ""),
                                 r.get("name", ""), r.get("unit", ""), r.get("direction", "")]))
        for p in plan:
            if p["item_id"] == r["item_id"]:
                lines.append("    %s weight=%s target=%s %s" % (p["period"], p.get("weight", ""), p.get("target_value", ""),
                                                            ("text=" + p["target_text"].replace("\n", " ⏎ ")) if p.get("target_text") and p.get("target_text") != p.get("target_value") else ""))
    checks = {}
    for c in wb.rows("Issue checks"):
        checks[c["issue_id"]] = c.get("your_verdict") or c.get("verdict")
    open_issues = [i for i in wb.rows("Issues") if checks.get(i["issue_id"]) not in ("fixed", "obsolete")]
    lines.append("")
    lines.append("== open issues (check each one against the new version)")
    for i in open_issues:
        lines.append("%s | raised in %s | scope %s | %s | %s" % (i["issue_id"], i["raised_in"], i["scope"], i["category"], i["text"]))
    if not open_issues:
        lines.append("(none)")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2

    def opt(name, default=None):
        if name in argv:
            i = argv.index(name)
            v = argv[i + 1]
            del argv[i:i + 2]
            return v
        return default
    if argv[0] == "--workbook":
        wb = argv[1]
        sys.stdout.write(workbook_text(wb, opt("--iteration"), opt("--in-force")))
        return 0
    chunk = opt("--chunk")
    max_chars = int(opt("--max-chars", MAX_CHARS))
    out_dir = opt("--out")
    parts = chunks(source_blocks(argv[0]), max_chars)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        for i, c in enumerate(parts, start=1):
            with open(os.path.join(out_dir, "chunk_%d.txt" % i), "w", encoding="utf-8") as f:
                f.write("# chunk %d/%d of %s\n%s" % (i, len(parts), os.path.basename(argv[0]), c))
        print("%d chunk(s) written to %s" % (len(parts), out_dir))
        return 0
    if chunk:
        k = int(chunk)
        sys.stdout.write("# chunk %d/%d\n%s" % (k, len(parts), parts[k - 1]))
    else:
        for i, c in enumerate(parts, start=1):
            sys.stdout.write("# chunk %d/%d\n%s" % (i, len(parts), c))
    return 0


if __name__ == "__main__":
    sys.exit(main())
