"""Weight as a share of the whole scorecard (Plan.weight_of_total), computed by the script.

Plan.weight stays exactly as the source writes it (it is checked against the source cell). Many
forms give a KR's weight as a share of its objective (Iterations.weight_basis = within_objective or
mixed); then the KR's share of the whole scorecard is objective weight × KR weight. Objectives,
RUN/KPI lines and every row of an of_total form keep their own weight. The result is in the
iteration's own scale (fraction or percent), so it reads like Plan.weight.

The workbook keeps both columns; the pages show only weight_of_total (user's decision, 2026-12-11)."""
from __future__ import annotations

from schema import to_float


def _fmt(v: float) -> str:
    """A plain number without float noise: 0.4 * 0.5 → '0.2'."""
    t = "%.10f" % v
    return t.rstrip("0").rstrip(".") if "." in t else t


def of_total(wb, iteration_id: str) -> tuple[dict, list]:
    """({(item_id, period): weight_of_total as text}, [(item_id, period, reason)] that could not be
    converted). Rows without a weight are left out."""
    it = wb.iteration(iteration_id) or {}
    basis = it.get("weight_basis") or "of_total"
    scale = 100.0 if it.get("weight_scale") == "percent" else 1.0
    items = {r["item_id"]: r for r in wb.items(iteration_id)}
    plan = wb.plan(iteration_id)
    own = {(p["item_id"], p["period"]): to_float(p.get("weight", "")) for p in plan}
    out, unknown = {}, []
    for p in plan:
        key = (p["item_id"], p["period"])
        w = own.get(key)
        if w is None:
            continue
        item = items.get(p["item_id"], {})
        if item.get("kind") == "kr" and basis in ("within_objective", "mixed"):
            parent = item.get("parent_id") or ""
            ow = own.get((parent, p["period"]))
            if ow is None:
                ow = own.get((parent, "FY"))
            if ow is None:
                unknown.append((p["item_id"], p["period"], "objective %s has no weight" % (parent or "?")))
                continue
            w = ow * w / scale
        out[key] = _fmt(w)
    return out, unknown


def fill(wb) -> list:
    """Write Plan.weight_of_total for every plan iteration; returns the rows that could not be
    converted as (iteration_id, item_id, period, reason)."""
    problems = []
    for it in wb.plan_iterations():
        iid = it["iteration_id"]
        vals, unknown = of_total(wb, iid)
        for p in wb.rows("Plan"):
            if p["iteration_id"] == iid:
                p["weight_of_total"] = vals.get((p["item_id"], p["period"]), "")
        problems.extend((iid,) + u for u in unknown)
    return problems


def index(wb, iteration_id: str) -> dict:
    """{(item_id, period): weight_of_total} for the pages (computed, so pages never depend on a refresh)."""
    return of_total(wb, iteration_id)[0] if iteration_id else {}


def shown_plan(wb, iteration_id: str) -> list:
    """The iteration's Plan rows with `weight` replaced by the scorecard share in percent, for the
    pages and change detection only (the workbook keeps both). Always percent, whatever the
    iteration's scale, so versions in different scales compare and print alike (review 2026-12-11,
    K2/K4/K5). A KR whose objective has no weight shows no weight."""
    if not iteration_id:
        return []
    idx = index(wb, iteration_id)
    factor = 1.0 if (wb.iteration(iteration_id) or {}).get("weight_scale") == "percent" else 100.0

    def pct(v):
        f = to_float(v)
        return "" if f is None else _fmt(f * factor)
    return [dict(p, weight=pct(idx.get((p["item_id"], p["period"]), ""))) for p in wb.plan(iteration_id)]
