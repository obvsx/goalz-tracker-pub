"""Minimal xlsx reader and writer, standard library only.

Writer: inline strings, a bold header row, frozen header, numbers for the
columns listed in ``Sheet.numeric``. Reader: any valid xlsx (shared strings,
rich text, inline strings, booleans, errors, numbers), resolved through the
workbook relationships rather than file names. Every value comes back as text.
"""
from __future__ import annotations

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PNS = "http://schemas.openxmlformats.org/package/2006/relationships"
_Q = "{%s}" % NS


@dataclass
class Sheet:
    name: str
    header: list
    rows: list
    numeric: set = field(default_factory=set)
    all_numeric: bool = False   # every number-looking cell is written as a number
    state: str = "visible"      # or "hidden"


# ---------------------------------------------------------------- writing

def _col_letter(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


_NUM_RE = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _cell(ref: str, value: str, numeric: bool, style: int) -> str:
    s = ' s="%d"' % style if style else ""
    if value == "" or value is None:
        return ""
    value = str(value)
    if numeric and _NUM_RE.match(value):
        return '<c r="%s"%s><v>%s</v></c>' % (ref, s, value)
    text = escape(_BAD_XML.sub("", value))
    return '<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, s, text)


def _sheet_xml(sh: Sheet) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="%s" xmlns:r="%s">' % (NS, RNS),
           '<sheetViews><sheetView workbookViewId="0">'
           '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
           '</sheetView></sheetViews><sheetData>']
    cells = "".join(_cell(_col_letter(i) + "1", h, False, 1) for i, h in enumerate(sh.header))
    out.append('<row r="1">%s</row>' % cells)
    numeric_idx = {i for i, h in enumerate(sh.header) if h in sh.numeric}
    for r, row in enumerate(sh.rows, start=2):
        cells = "".join(_cell(_col_letter(i) + str(r), v, sh.all_numeric or i in numeric_idx, 0)
                        for i, v in enumerate(row))
        out.append('<row r="%d">%s</row>' % (r, cells))
    out.append("</sheetData></worksheet>")
    return "".join(out)


_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<styleSheet xmlns="%s">'
           '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
           '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
           '<fills count="2"><fill><patternFill patternType="none"/></fill>'
           '<fill><patternFill patternType="gray125"/></fill></fills>'
           '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
           '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
           '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
           '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
           '</styleSheet>') % NS


def write_workbook(path: str, sheets: list) -> None:
    tmp = path + ".tmp"
    n = len(sheets)
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>',
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    for i in range(1, n + 1):
        ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % i)
    ct.append("</Types>")
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="%s"><Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>') % PNS
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<workbook xmlns="%s" xmlns:r="%s"><sheets>' % (NS, RNS)]
    wbrels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<Relationships xmlns="%s">' % PNS]
    for i, sh in enumerate(sheets, start=1):
        st = ' state="hidden"' if sh.state == "hidden" else ""
        wb.append('<sheet name="%s" sheetId="%d"%s r:id="rId%d"/>' % (escape(sh.name, {'"': "&quot;"}), i, st, i))
        wbrels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i, i))
    wb.append("</sheets></workbook>")
    wbrels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' % (n + 1))
    wbrels.append("</Relationships>")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(wbrels))
        z.writestr("xl/styles.xml", _STYLES)
        for i, sh in enumerate(sheets, start=1):
            z.writestr("xl/worksheets/sheet%d.xml" % i, _sheet_xml(sh))
    os.replace(tmp, path)


# ---------------------------------------------------------------- reading

def _num_text(v: str) -> str:
    try:
        f = float(v)
    except ValueError:
        return v
    if f != f or f in (float("inf"), float("-inf")):
        return v
    if f.is_integer() and abs(f) < 1e16:
        return str(int(f))
    return repr(f)


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _text_of(el) -> str:
    # <si> or <is>: either <t> directly or rich-text runs <r><t>; skip phonetic <rPh>.
    parts = []
    for child in el:
        tag = child.tag.replace(_Q, "")
        if tag == "t":
            parts.append(child.text or "")
        elif tag == "r":
            for t in child.iter(_Q + "t"):
                parts.append(t.text or "")
    return "".join(parts)


def _resolve(base_dir: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    parts = (base_dir + "/" + target).split("/")
    out = []
    for p in parts:
        if p == "..":
            if out:
                out.pop()
        elif p and p != ".":
            out.append(p)
    return "/".join(out)


def _workbook_part(z: zipfile.ZipFile) -> str:
    root = ET.fromstring(z.read("_rels/.rels"))
    for rel in root:
        if rel.get("Type", "").endswith("/officeDocument"):
            return _resolve("", rel.get("Target"))
    return "xl/workbook.xml"


def read_sheets_raw(path: str) -> list:
    """[(name, state, {(row, col): text})] in workbook order. Rows/cols are 0-based."""
    with zipfile.ZipFile(path) as z:
        wb_part = _workbook_part(z)
        wb_dir = wb_part.rsplit("/", 1)[0] if "/" in wb_part else ""
        rels_part = (wb_dir + "/" if wb_dir else "") + "_rels/" + wb_part.rsplit("/", 1)[-1] + ".rels"
        rels = {}
        shared_part = None
        for rel in ET.fromstring(z.read(rels_part)):
            target = _resolve(wb_dir, rel.get("Target"))
            rels[rel.get("Id")] = target
            if rel.get("Type", "").endswith("/sharedStrings"):
                shared_part = target
        shared = []
        if shared_part and shared_part in z.namelist():
            for si in ET.fromstring(z.read(shared_part)).iter(_Q + "si"):
                shared.append(_text_of(si))
        wb = ET.fromstring(z.read(wb_part))
        out = []
        for sh in wb.iter(_Q + "sheet"):
            rid = sh.get("{%s}id" % RNS)
            part = rels.get(rid)
            if not part or part not in z.namelist():
                continue
            cells = {}
            root = ET.fromstring(z.read(part))
            auto_row = 0
            for row in root.iter(_Q + "row"):
                r_attr = row.get("r")
                r = int(r_attr) - 1 if r_attr else auto_row
                auto_row = r + 1
                auto_col = 0
                for c in row.iter(_Q + "c"):
                    ref = c.get("r")
                    col = _col_index(ref) if ref else auto_col
                    auto_col = col + 1
                    t = c.get("t", "n")
                    v = c.find(_Q + "v")
                    if t == "inlineStr":
                        is_ = c.find(_Q + "is")
                        val = _text_of(is_) if is_ is not None else ""
                    elif v is None:
                        val = ""
                    elif t == "s":
                        idx = int(v.text or 0)
                        val = shared[idx] if idx < len(shared) else ""
                    elif t == "b":
                        val = "TRUE" if (v.text or "") == "1" else "FALSE"
                    elif t in ("e", "str"):
                        val = v.text or ""
                    else:
                        val = _num_text(v.text or "")
                    if val != "":
                        cells[(r, col)] = val
            out.append((sh.get("name"), sh.get("state", "visible"), cells))
        return out


def read_workbook(path: str) -> list:
    sheets = []
    for name, _state, cells in read_sheets_raw(path):
        if not cells:
            sheets.append(Sheet(name, [], []))
            continue
        width = max(c for _, c in cells) + 1
        height = max(r for r, _ in cells) + 1
        header = [cells.get((0, c), "") for c in range(width)]
        while header and header[-1] == "":
            header.pop()
        width = len(header)
        rows = []
        for r in range(1, height):
            row = [cells.get((r, c), "") for c in range(width)]
            rows.append(row)
        while rows and not any(rows[-1]):
            rows.pop()
        sheets.append(Sheet(name, header, rows))
    return sheets
