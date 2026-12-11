"""Parse the multi-section CSV the model writes for one iteration.

    [Iterations]
    iteration_id,type,scope,...
    P1,plan,FY,...

    [Items]
    iteration_id,item_id,kind,...
    P1,G01,objective,...

A section starts with a line `[<Sheet name>]`, then a header row, then data rows.
Tolerated: UTF-8 BOM, CRLF, blank lines, Markdown code fences, `;` delimiter.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

from schema import MODEL_SHEETS, load_spec

BEGIN = "=== BEGIN ==="
END = "=== END ==="
_SECTION = re.compile(r"^\s*\[([^\]]+)\]\s*[,;]*\s*$")


class IterFileError(Exception):
    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = list(errors)


@dataclass
class Row:
    sheet: str
    line: int
    values: dict


def extract_marked(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    b = text.find(BEGIN)
    e = text.find(END, b + 1 if b >= 0 else 0)
    if b < 0 or e < 0:
        raise IterFileError(["markers missing: put the CSV between a line '%s' and a line '%s'" % (BEGIN, END)])
    body = text[b + len(BEGIN):e]
    if body.startswith("\n"):
        body = body[1:]
    return body


def _clean_lines(text: str) -> list:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    return text.split("\n")


def _is_fence(ln: str) -> bool:
    return ln.strip().startswith("```")


def _still_quoted(line: str, in_quote: bool, delims: str) -> bool:
    """Whether a quoted CSV value is still open at the end of `line`, read the way csv.reader does:
    a quote opens a value only at the start of a field, and "" inside a value is a literal quote.
    Lines of a value that spans several lines (a multi-line text copied from a cell) can look like a
    section header or a ``` fence; they are text, not structure."""
    at_start = not in_quote
    i = 0
    while i < len(line):
        c = line[i]
        if in_quote:
            if c == '"':
                if line[i + 1:i + 2] == '"':
                    i += 2
                    continue
                in_quote = False
        elif c == '"' and at_start:
            in_quote = True
        elif c in delims:
            at_start = True
            i += 1
            continue
        at_start = False
        i += 1
    return in_quote


def parse_iteration(text: str) -> dict:
    spec = load_spec()
    lines = _clean_lines(text)
    errors = []
    sections = []  # (name, header_line_no, [(line_no, text)])
    current = None
    in_quote = False  # inside a quoted value that spans lines
    quote_line = 0  # where that value starts
    delims = ",;"  # until the section's header line shows which one it uses
    header_seen = False
    for i, ln in enumerate(lines, start=1):
        if in_quote:
            current[2].append((i, ln))
            in_quote = _still_quoted(ln, True, delims)
            continue
        if _is_fence(ln):
            ln = ""  # a Markdown fence around the CSV; blank keeps the line numbers
        m = _SECTION.match(ln)
        if m:
            name = m.group(1).strip()
            match = [s for s in MODEL_SHEETS if s.lower() == name.lower()]
            if not match:
                errors.append("line %d: unknown section [%s]; allowed: %s" % (i, name, ", ".join("[%s]" % s for s in MODEL_SHEETS)))
                current = None
                continue
            current = (match[0], i, [])
            sections.append(current)
            delims, header_seen = ",;", False
            continue
        if current is None:
            if ln.strip():
                errors.append("line %d: text outside a section; start with a line like [Iterations]" % i)
            continue
        if ln.strip() and not header_seen:
            delims = ";" if ln.count(";") > ln.count(",") else ","
            header_seen = True
        current[2].append((i, ln))
        in_quote = _still_quoted(ln, False, delims)
        quote_line = i
    if in_quote:
        errors.append("line %d: a quoted value is never closed; every \" that opens a value needs a closing \"" % quote_line)

    out = {}
    seen = set()
    for name, sec_line, body in sections:
        if name in seen:
            errors.append("line %d: section [%s] appears twice; put all its rows under one header" % (sec_line, name))
            continue
        seen.add(name)
        out[name] = []
        # first non-blank line is the header
        body = [(n, t) for n, t in body]
        while body and not body[0][1].strip():
            body.pop(0)
        if not body:
            continue
        hdr_no, hdr = body[0]
        delim = ";" if hdr.count(";") > hdr.count(",") else ","
        rest = body[1:]
        header = [h.strip().lstrip("﻿") for h in next(csv.reader([hdr], delimiter=delim))]
        while header and header[-1] == "":
            header.pop()
        allowed = spec.sheet(name).names
        bad_cols = False
        for h in header:
            if h not in allowed:
                errors.append("line %d [%s] %s: unknown column; allowed: %s" % (hdr_no, name, h, ", ".join(allowed)))
                bad_cols = True
        if len(set(header)) != len(header):
            errors.append("line %d [%s]: a column name repeats in the header" % (hdr_no, name))
            bad_cols = True
        if bad_cols:
            continue
        # parse the rest with csv so quoted multi-line values work; map line numbers
        buf = "\n".join(t for _, t in rest)
        line_nos = [n for n, _ in rest]
        reader = csv.reader(io.StringIO(buf), delimiter=delim)
        try:
            while True:
                start_idx = reader.line_num  # lines consumed so far
                try:
                    rec = next(reader)
                except StopIteration:
                    break
                if start_idx < len(line_nos):
                    # skip blank lines that precede the record
                    j = start_idx
                    while j < len(rest) and not rest[j][1].strip():
                        j += 1
                    line_no = line_nos[j] if j < len(line_nos) else line_nos[-1]
                else:
                    line_no = line_nos[-1] if line_nos else hdr_no
                if not rec or not any(c.strip() for c in rec):
                    continue
                while len(rec) > len(header) and rec[-1].strip() == "":
                    rec.pop()
                if len(rec) > len(header):
                    errors.append("line %d [%s]: %d values but the header has %d columns (quote text that contains '%s')" % (line_no, name, len(rec), len(header), delim))
                    continue
                vals = {h: "" for h in allowed}
                for h, v in zip(header, rec):
                    vals[h] = v
                out[name].append(Row(name, line_no, vals))
        except csv.Error as e:
            errors.append("[%s] CSV error: %s" % (name, e))
    if not sections and not errors:
        errors.append("no sections found; the file must start with a line like [Iterations]")
    if errors:
        raise IterFileError(errors)
    return out


def render_iteration(sections: dict) -> str:
    """Inverse helper: {sheet: [dict]} → file text (used by tests, examples and the driver)."""
    spec = load_spec()
    parts = []
    for name in MODEL_SHEETS:
        rows = sections.get(name)
        if not rows:
            continue
        cols = [c for c in spec.sheet(name).names if any((r.get(c) or "") != "" for r in rows)]
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in cols])
        parts.append("[%s]\n%s" % (name, buf.getvalue()))
    return "\n".join(parts)
