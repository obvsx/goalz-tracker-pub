"""The goal workbook as rows of dicts, plus the plan-in-force rules."""
from __future__ import annotations

import re
from dataclasses import dataclass

from schema import load_spec
from xlsx import Sheet, read_workbook, write_workbook

NUMERIC_TYPES = ("number", "integer", "percent")


@dataclass
class PlanRef:
    fy: str | None
    quarter: str | None
    provisional: bool


def iter_num(iteration_id: str) -> int:
    m = re.match(r"^[PF](\d+)$", iteration_id or "")
    return int(m.group(1)) if m else 0


def _pick(plans: list, period: str):
    """(FY plan, quarter overlay) in force for `period` among `plans` (sheet order)."""
    fy = q = None
    for p in plans:
        if p["scope"] == "FY":
            fy, q = p["iteration_id"], None  # a later FY restates everything
        elif p["scope"] == period:
            q = p["iteration_id"]
    return fy, q


class Workbook:
    def __init__(self):
        self.spec = load_spec()
        self.data = {}      # sheet name -> list[dict]
        self.headers = {}   # sheet name -> header list (spec columns + any extras)
        self.extra_sheets = []  # Sheet objects not in the spec, kept as they are
        self.read_sheets = None  # sheet names found by load(); None for a new workbook
        for s in self.spec.sheets:
            self.data[s.name] = []
            self.headers[s.name] = list(s.names)

    # ------------------------------------------------------------ io
    @classmethod
    def load(cls, path: str) -> "Workbook":
        wb = cls()
        known = {s.name for s in wb.spec.sheets}
        wb.read_sheets = []
        for sh in read_workbook(path):
            wb.read_sheets.append(sh.name)
            if sh.name not in known:
                wb.extra_sheets.append(sh)
                continue
            spec_cols = wb.spec.sheet(sh.name).names
            header = list(spec_cols) + [h for h in sh.header if h and h not in spec_cols]
            wb.headers[sh.name] = header
            rows = []
            for r in sh.rows:
                d = {h: "" for h in header}
                for i, h in enumerate(sh.header):
                    if h and i < len(r):
                        d[h] = r[i].strip() if isinstance(r[i], str) else str(r[i])
                if any(d.values()):
                    rows.append(d)
            wb.data[sh.name] = rows
        wb._dates_from_excel()
        return wb

    def _dates_from_excel(self) -> None:
        """A date typed in Excel is stored as a serial number (46067); read it as ISO (2026-02-14)
        so pages, checklist and export show a date."""
        from schema import _date
        serial = re.compile(r"^\d{5}(\.0+)?$")
        for s in self.spec.sheets:
            cols = [c.name for c in s.columns if c.type == "date"]
            for r in self.data[s.name]:
                for c in cols:
                    if serial.match(r.get(c) or ""):
                        r[c] = _date(r[c])[0]
        for r in self.data["About"]:
            if r.get("key") == "goals_due" and serial.match(r.get("value") or ""):
                r["value"] = _date(r["value"])[0]

    def renamed_sheets(self) -> dict:
        """{spec sheet: the sheet that looks like it after a rename in Excel} for spec sheets the
        file does not have, e.g. {"Plan": "Plan (2)"}. A sheet with no look-alike maps to ""."""
        if self.read_sheets is None:
            return {}
        extra = [sh.name for sh in self.extra_sheets]
        out = {}
        for s in self.spec.sheets:
            if s.name in self.read_sheets:
                continue
            like = [x for x in extra if x.strip().lower().startswith(s.name.lower())]
            out[s.name] = like[0] if len(like) == 1 else ""
        return out

    def save(self, path: str) -> None:
        sheets = []
        renamed = {k for k, v in self.renamed_sheets().items() if v}
        for s in self.spec.sheets:
            if s.name in renamed and not self.data[s.name]:
                continue  # never add an empty twin next to the user's renamed sheet
            header = self.headers[s.name]
            numeric = {c.name for c in s.columns if c.type in NUMERIC_TYPES}
            rows = [[r.get(h, "") for h in header] for r in self.data[s.name]]
            sheets.append(Sheet(s.name, header, rows, numeric))
        sheets.extend(self.extra_sheets)
        write_workbook(path, sheets)

    # ------------------------------------------------------------ rows
    def rows(self, sheet: str) -> list:
        return self.data[sheet]

    def add_rows(self, sheet: str, rows: list) -> None:
        header = self.headers[sheet]
        for r in rows:
            self.data[sheet].append({h: r.get(h, "") for h in header})

    def replace_rows(self, sheet: str, rows: list) -> None:
        self.data[sheet] = []
        self.add_rows(sheet, rows)

    def about(self) -> dict:
        return {r["key"]: r["value"] for r in self.data["About"]}

    def iterations(self) -> list:
        return list(self.data["Iterations"])

    def iteration(self, iteration_id: str) -> dict | None:
        for r in self.data["Iterations"]:
            if r["iteration_id"] == iteration_id:
                return r
        return None

    def items(self, iteration_id: str) -> list:
        return [r for r in self.data["Items"] if r["iteration_id"] == iteration_id]

    def plan(self, iteration_id: str) -> list:
        return [r for r in self.data["Plan"] if r["iteration_id"] == iteration_id]

    def facts(self, iteration_id: str) -> list:
        return [r for r in self.data["Facts"] if r["iteration_id"] == iteration_id]

    def settings(self, iteration_id: str | None = None) -> dict:
        """Rules in force at `iteration_id` (inclusive), in sheet order; later rows win.

        With signed plans, only rules set in signed iterations up to that point count
        (see `rules_for_facts`). This helper returns the plain accumulation."""
        order = [r["iteration_id"] for r in self.data["Iterations"]]
        limit = order.index(iteration_id) if iteration_id in order else len(order) - 1
        allowed = set(order[: limit + 1])
        out = {}
        for r in self.data["Settings"]:
            if r["set_in"] in allowed:
                out[r["key"]] = r["value"]
        return out

    # ------------------------------------------------------------ versions
    def plan_iterations(self) -> list:
        return [r for r in self.data["Iterations"] if r["type"] == "plan"]

    def latest_signed_plan(self) -> str | None:
        signed = [r["iteration_id"] for r in self.plan_iterations() if r.get("signed") == "yes"]
        return signed[-1] if signed else None

    def latest_plan(self) -> str | None:
        p = self.plan_iterations()
        return p[-1]["iteration_id"] if p else None

    def plan_in_force(self, period: str, before: str | None = None, latest: bool = False) -> PlanRef:
        """The FY plan and quarter overlay that set `period`: signed plans when any exist,
        otherwise the latest drafts (provisional). With `latest`, the newest plans whatever
        their signature; provisional when any of them is unsigned (draft view/export)."""
        if latest:
            plans = self.plan_iterations()
            if before is not None:
                ids = [r["iteration_id"] for r in self.data["Iterations"]]
                if before in ids:
                    allowed = set(ids[: ids.index(before) + 1])
                    plans = [p for p in plans if p["iteration_id"] in allowed]
            ref = self._fallback(plans, period, lambda rows: PlanRef(*_pick(rows, period), False)) \
                or PlanRef(*_pick(plans, period), False)
            unsigned = any((self.iteration(x) or {}).get("signed") != "yes" for x in (ref.fy, ref.quarter) if x)
            return PlanRef(ref.fy, ref.quarter, unsigned)
        return self._plan_in_force(period, before)

    def _sets_period(self, fy: str | None, q: str | None, period: str) -> bool:
        for it_id in (fy, q):
            if it_id and any(p["period"] == period for p in self.plan(it_id)):
                return True
        return False

    def _fallback(self, plans: list, period: str, make) -> PlanRef | None:
        """Past periods keep their goals: when the newest plans set nothing for `period` (e.g. a
        mid-year version that restates only Q3, Q4 and FY), the period is scored against the
        newest earlier plan state that did set it. None when no plan ever set the period."""
        for k in range(len(plans), 0, -1):
            fy, q = _pick(plans[:k], period)
            if self._sets_period(fy, q, period):
                return make(plans[:k])
        return None

    def _plan_in_force(self, period: str, before: str | None = None) -> PlanRef:
        plans = self.plan_iterations()
        if before is not None:
            ids = [r["iteration_id"] for r in self.data["Iterations"]]
            if before in ids:
                cut = ids.index(before)
                allowed = set(ids[: cut + 1])
                plans = [p for p in plans if p["iteration_id"] in allowed]

        signed = [p for p in plans if p.get("signed") == "yes"]
        if signed:
            ref = self._fallback(signed, period, lambda rows: PlanRef(*_pick(rows, period), False))
            return ref or PlanRef(*_pick(signed, period), False)
        ref = self._fallback(plans, period, lambda rows: PlanRef(*_pick(rows, period), True))
        return ref or PlanRef(*_pick(plans, period), True)

    def fact_iterations(self) -> list:
        return [r for r in self.data["Iterations"] if r["type"] == "fact"]

    def fact_iteration_for(self, period: str) -> str | None:
        """The latest fact iteration (sheet order) that has at least one Facts row for `period`."""
        with_rows = {f["iteration_id"] for f in self.data["Facts"] if f.get("period") == period}
        found = None
        for it in self.fact_iterations():
            if it["iteration_id"] in with_rows:
                found = it["iteration_id"]
        return found

    FACT_VALUE_FIELDS = ("fact_value", "fact_text", "agreed_attainment", "reported_attainment")

    def facts_in_force(self, period: str, upto: str | None = None) -> dict:
        """{item_id: Facts row} for `period`, merged across fact iterations in sheet order:
        the latest row per item wins, so a results file that restates one value keeps the
        other results of the period. A row with no value at all never hides an earlier one.
        `upto` limits the merge to fact iterations up to and including that one."""
        order = [it["iteration_id"] for it in self.fact_iterations()]
        if upto is not None:
            if upto not in order:
                return {}
            order = order[: order.index(upto) + 1]
        rank = {fid: i for i, fid in enumerate(order)}
        out, at = {}, {}
        for f in self.data["Facts"]:
            fid = f.get("iteration_id")
            if f.get("period") != period or fid not in rank:
                continue
            if not any((f.get(k) or "").strip() for k in self.FACT_VALUE_FIELDS):
                continue
            iid = f.get("item_id")
            if iid not in at or rank[fid] >= at[iid]:
                out[iid], at[iid] = f, rank[fid]
        return out

    def results_confirmed(self, period: str) -> bool | None:
        """Whether the results used for `period` are confirmed: every fact iteration that
        supplies one of them is signed. None without facts."""
        fid = self.fact_iteration_for(period)
        if fid is None:
            return None
        used = {f["iteration_id"] for f in self.facts_in_force(period).values()} or {fid}
        return all((self.iteration(x) or {}).get("signed") == "yes" for x in used)

    def plan_rows_in_force(self, period: str, before: str | None = None, latest: bool = False):
        """{item_id: (item_row, plan_row)} for a period, quarter overlay first, then FY."""
        ref = self.plan_in_force(period, before, latest)
        out = {}
        for it_id in (ref.fy, ref.quarter):
            if not it_id:
                continue
            items = {r["item_id"]: r for r in self.items(it_id)}
            for p in self.plan(it_id):
                if p["period"] == period and p["item_id"] in items:
                    out[p["item_id"]] = (items[p["item_id"]], p)
        return ref, out

    def rules_for(self, plan_iteration: str | None, provisional: bool) -> dict:
        """Scoring rules: those set in signed plans up to `plan_iteration`; when nothing is
        signed (provisional), the draft rules up to it."""
        order = [r["iteration_id"] for r in self.data["Iterations"]]
        upto = order.index(plan_iteration) if plan_iteration in order else len(order) - 1
        signed = {r["iteration_id"] for r in self.data["Iterations"] if r.get("signed") == "yes"}
        out = {}
        for r in self.data["Settings"]:
            if r["set_in"] not in order[: upto + 1]:
                continue
            if not provisional and r["set_in"] not in signed:
                continue
            out[r["key"]] = r["value"]
        return out
