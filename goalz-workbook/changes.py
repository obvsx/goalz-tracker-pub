"""Field-level change detection between two plan versions, with direction-aware warnings.

Pure data: no I/O. The workbook's own matching (`change_kind`, `came_from`) decides which old item
a new one is compared with; nothing here re-matches by name.

    diff_items(prev_item, prev_plan, item, plan) -> [FieldChange]
    predecessors(wb, a, b) -> {item_id in b: item_id in a | None (new) | RESTRUCTURED}
    item_changes(wb, a, b) -> [ItemChange]   (every item of b, plus removed items of a)
    summarise(wb, a, b) -> {changed, moved, split, merged, new, removed, restructured, eased, methodology, unit}
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

RESTRUCTURED = "restructured"

# Items columns that are compared. Identity, matching and bookkeeping columns are not.
NOT_COMPARED = {"iteration_id", "item_id", "kind", "parent_id", "change_kind", "came_from", "changed_fields",
                "match_basis", "confidence", "source", "source_problem", "change_note", "prev_year_item"}
TEXT_FIELDS = ("name", "methodology", "formula", "data_source", "aggregation_detail", "benchmark",
               "baseline_text", "responsible_unit")
TEXT_FLAG = {"name": "reworded", "methodology": "methodology", "formula": "methodology"}
PLAN_FIELDS = ("weight", "target_value", "target_text", "min_value", "max_value", "min_coef", "target_coef", "max_coef")
EASED_FIELDS = ("target_value", "min_value")  # direction-aware
TARGET_FIELDS = ("target_value", "target_text", "min_value", "max_value")  # carry the `unit` flag
LOW_CONFIDENCE = ("similar_meaning", "position")
PERIOD_ORDER = ("Q1", "Q2", "Q3", "Q4", "FY")


@dataclass(frozen=True)
class FieldChange:
    field: str            # Items or Plan column name
    period: str | None    # Plan fields: the period; Items fields: None
    old: str
    new: str
    flags: tuple = ()     # subset of ("eased", "tightened", "reworded", "methodology", "unit")


@dataclass
class ItemChange:
    item_id: str                   # id in the newer version (removed: the old id)
    kind: str                      # same | changed | new | removed | moved | split | merged | restructured
    item: dict | None              # row in b (None for removed)
    prev: dict | None              # row in a (None for new / restructured)
    changes: list = field(default_factory=list)
    came_from: tuple = ()          # ids in a (moved, split, merged, restructured)
    low_confidence: bool = False

    @property
    def flags(self) -> set:
        return {f for c in self.changes for f in c.flags}


# ---------------------------------------------------------------- values

_WS = re.compile(r"\s+")


def normalise_text(s: str) -> str:
    """Trim, collapse whitespace, casefold, ё → е: reformatting is never a change."""
    s = _WS.sub(" ", (s or "").replace(" ", " ")).strip().casefold()
    return s.replace("ё", "е")


def _dec(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return Decimal(s.replace(",", ".").replace(" ", ""))
    except InvalidOperation:
        return None


def same_value(a: str, b: str) -> bool:
    """Equal as decimals when both parse (12 == 12.0), else equal after normalise_text."""
    da, db = _dec(a), _dec(b)
    if da is not None and db is not None:
        return da == db
    return normalise_text(a) == normalise_text(b)


# ---------------------------------------------------------------- one item

def _compared_item_fields(item: dict, prev_item: dict) -> list:
    try:
        from schema import load_spec
        names = load_spec().sheet("Items").names
    except Exception:  # pragma: no cover - spec is always present in the kit
        names = sorted(set(item) | set(prev_item))
    return [c for c in names if c not in NOT_COMPARED]


def _known_direction(prev_item: dict, item: dict) -> str | None:
    d_old, d_new = (prev_item.get("direction") or ""), (item.get("direction") or "")
    if d_new in ("higher_better", "lower_better") and (d_old == d_new or not d_old):
        return d_new
    return None


def diff_items(prev_item: dict, prev_plan: list, item: dict, plan: list) -> list:
    """Field changes from (prev_item, prev_plan) to (item, plan). Plan lists are this item's rows."""
    out = []
    unit_changed = not same_value(prev_item.get("unit", ""), item.get("unit", ""))
    direction = _known_direction(prev_item, item)
    for c in _compared_item_fields(item, prev_item):
        a, b = prev_item.get(c, "") or "", item.get(c, "") or ""
        if same_value(a, b):
            continue
        flags = []
        if c in TEXT_FLAG:
            flags.append(TEXT_FLAG[c])
        if c == "unit":
            flags.append("unit")
        if c == "threshold_min":
            da, db = _dec(a), _dec(b)
            if da is not None and db is not None:
                flags.append("eased" if db < da else "tightened")
        out.append(FieldChange(c, None, a, b, tuple(flags)))
    pp = {r.get("period"): r for r in prev_plan}
    np_ = {r.get("period"): r for r in plan}
    periods = [p for p in PERIOD_ORDER if p in pp or p in np_] + sorted(
        p for p in set(pp) | set(np_) if p not in PERIOD_ORDER and p)
    for period in periods:
        ro, rn = pp.get(period, {}), np_.get(period, {})
        for c in PLAN_FIELDS:
            a, b = ro.get(c, "") or "", rn.get(c, "") or ""
            if c == "target_text" and (_dec(ro.get("target_value")) is not None or _dec(rn.get("target_value")) is not None):
                continue  # the number already carries it; the text only repeats it
            if same_value(a, b):
                continue
            flags = []
            if c in TARGET_FIELDS and unit_changed:
                flags.append("unit")
            elif c in EASED_FIELDS and direction:
                da, db = _dec(a), _dec(b)
                if da is not None and db is not None:
                    lower = db < da
                    eased = lower if direction == "higher_better" else not lower
                    flags.append("eased" if eased else "tightened")
            out.append(FieldChange(c, period, a, b, tuple(flags)))
    return out


# ---------------------------------------------------------------- versions

def chain(wb, a: str, b: str) -> list:
    """[b, …, a] following based_on; ValueError when b's chain does not reach a."""
    seen = [b]
    cur = b
    while cur != a:
        it = wb.iteration(cur) or {}
        nxt = it.get("based_on") or ""
        if not nxt or nxt in seen:
            raise ValueError("%s is not based on %s (chain: %s)" % (b, a, " ← ".join(seen)))
        seen.append(nxt)
        cur = nxt
    return seen


def _back(wb, ch, idx, item_id, cache):
    """(ids in the oldest version, restructured?) for item_id as it stands in ch[idx]."""
    if idx == len(ch) - 1:
        return {item_id}, False
    key = (idx, item_id)
    if key in cache:
        return cache[key]
    rows = {r["item_id"]: r for r in wb.items(ch[idx])}
    older = {r["item_id"] for r in wb.items(ch[idx + 1])}
    row = rows.get(item_id)
    res = (set(), False)
    if row is not None:
        ck = row.get("change_kind") or ("same" if item_id in older else "new")
        froms = [x for x in (row.get("came_from") or "").split(";") if x]
        if ck in ("same", "changed"):
            res = _back(wb, ch, idx + 1, item_id, cache)
        elif ck == "moved" and froms:
            res = _back(wb, ch, idx + 1, froms[0], cache)
        elif ck in ("split", "merged"):
            ids = set()
            for x in froms:
                ids |= _back(wb, ch, idx + 1, x, cache)[0]
            res = (ids, True)
        else:
            res = (set(), False)
            if ck not in ("new", "removed") and item_id in older:
                res = _back(wb, ch, idx + 1, item_id, cache)
    cache[key] = res
    return res


def _live(rows):
    return [r for r in rows if r.get("change_kind") != "removed"]


def predecessors(wb, a: str, b: str) -> dict:
    """item_id in b → item_id in a, None (new) or RESTRUCTURED (split/merged on the way)."""
    if a == b:
        return {r["item_id"]: r["item_id"] for r in _live(wb.items(b))}
    ch = chain(wb, a, b)
    in_a = {r["item_id"] for r in _live(wb.items(a))}
    cache = {}
    out = {}
    for r in _live(wb.items(b)):
        ids, restructured = _back(wb, ch, 0, r["item_id"], cache)
        if restructured:
            out[r["item_id"]] = RESTRUCTURED
        else:
            ids = [x for x in ids if x in in_a]
            out[r["item_id"]] = ids[0] if ids else None
    return out


def _shown_plans(wb, it_id) -> dict:
    """item_id → plan rows with weights as the pages show them: share of the scorecard in percent
    (review 2026-12-11 K4: a visible weight change is a change, a scale change alone is not)."""
    import weights
    out = {}
    for p in weights.shown_plan(wb, it_id):
        out.setdefault(p["item_id"], []).append(p)
    return out


def item_changes(wb, a: str, b: str) -> list:
    """Every live item of b with its kind, predecessor and field changes, then removed items of a."""
    items_a = {r["item_id"]: r for r in wb.items(a)}
    rows_b = wb.items(b)
    out = []
    if a == b:
        for r in _live(rows_b):
            out.append(ItemChange(r["item_id"], "same", r, r))
        return out
    ch = chain(wb, a, b)
    direct = len(ch) == 2
    plans_a, plans_b = _shown_plans(wb, a), _shown_plans(wb, b)
    cache = {}
    reached = set()
    for r in _live(rows_b):
        iid = r["item_id"]
        ids, restructured = _back(wb, ch, 0, iid, cache)
        ids_in_a = sorted(x for x in ids if x in items_a)
        reached |= set(ids_in_a)
        ck = r.get("change_kind") or ""
        low = (r.get("match_basis") or "") in LOW_CONFIDENCE
        if restructured:
            kind = ck if direct and ck in ("split", "merged") else RESTRUCTURED
            froms = tuple(x for x in (r.get("came_from") or "").split(";") if x) if direct else tuple(ids_in_a)
            out.append(ItemChange(iid, kind, r, None, [], froms, low))
            continue
        if not ids_in_a:
            out.append(ItemChange(iid, "new", r, None, [], (), False))
            continue
        pid = ids_in_a[0]
        prev = items_a[pid]
        diffs = diff_items(prev, plans_a.get(pid, []), r, plans_b.get(iid, []))
        if pid != iid:
            kind = "moved"
        else:
            kind = "changed" if diffs else "same"
        out.append(ItemChange(iid, kind, r, prev, diffs, (pid,) if pid != iid else (), low))
    for pid, prev in items_a.items():
        if prev.get("change_kind") == "removed" or pid in reached:
            continue
        out.append(ItemChange(pid, "removed", None, prev, [], (), False))
    return out


def summarise(wb, a: str, b: str) -> dict:
    keys = ("changed", "moved", "split", "merged", "new", "removed", RESTRUCTURED, "eased", "methodology", "unit")
    out = {k: 0 for k in keys}
    for c in item_changes(wb, a, b):
        if c.kind in out and c.kind != "same":
            out[c.kind] += 1
        fl = c.flags
        for w in ("eased", "methodology", "unit"):
            if w in fl:
                out[w] += 1
    return out
