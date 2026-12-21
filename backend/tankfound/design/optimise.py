"""Phase 8 - constrained optimisation of the ringwall design.

Only approved design variables change, inside the engineer's limits
(meta.limits) and schema bounds. Soil data, vendor loads, materials and
acceptance criteria are frozen.

Method (deterministic, exhaustive on a grid, no gradient):
  for each wall thickness t and footing thickness D on a 0.05/0.1 m grid
      find the narrowest footing width b (outward growth) for which every
      geometry-governed check passes; cost rises with b, so the narrowest is best
      then size reinforcement and anchors for that geometry at least cost
      verify with a full run of every check
  rank all verified candidates by the objective
Checks governed by the ground (tank pad bearing, settlement, SBC basis,
sliding) cannot be fixed by these variables; they are reported separately.
"""
from __future__ import annotations

import math
from typing import Optional

from ..core.result import CheckResult, Status
from .run import DesignInput, FieldValue, quantities, run_checks, validate_inputs
from .schema import BAR_DIAS, FIELD_BY_KEY, SPACINGS
from .suggest import SUGGESTED_SOURCE, _limit, _val, allowed

GROUND = ("BRG-PAD", "SET-", "BRG-SBC", "SEIS-SLIDE", "WIND-SLIDE")
GEOMETRY = ("BRG-RW", "UPL-", "OVT-", "FTG-SHEAR", "RW-TENSION")

RATE_KEYS = {"RCC total": "rate_rcc", "PCC below footing": "rate_pcc", "Excavation": "rate_excavation",
             "Backfill to FGL": "rate_backfill", "Reinforcement total": "rate_steel"}


def _set(inp: DesignInput, changes: dict[str, float]) -> DesignInput:
    new = inp.model_copy(deep=True)
    for k, v in changes.items():
        new.values[k] = FieldValue(value=round(v, 6), verified=False, source=SUGGESTED_SOURCE)
    return new


def _by_id(checks: list[CheckResult]) -> dict[str, CheckResult]:
    return {c.check_id: c for c in checks}


def blocking(c: CheckResult) -> bool:
    """FAIL, or a check that could not be evaluated because of an error. A check that is
    NOT_CHECKED only because it is not applicable or needs a field test does not block."""
    if c.status is Status.FAIL:
        return True
    return c.status is Status.NOT_CHECKED and any(m.startswith("error:") for m in c.missing_inputs)


def _fails(checks: list[CheckResult], prefixes: tuple[str, ...]) -> list[CheckResult]:
    return [c for c in checks if blocking(c) and c.check_id.startswith(prefixes)]


def cost(inp: DesignInput, objective: str) -> tuple[Optional[float], dict]:
    q = quantities(inp, validate_inputs(inp))
    items = {l["item"]: l["quantity"] for l in q["lines"]}
    if not items:
        return None, {"missing": q["missing"]}
    n = _val(inp, "n_anchors") or 0
    if objective == "cost":
        total, parts = 0.0, {}
        for item, key in RATE_KEYS.items():
            r = _val(inp, key)
            if r is None:
                return None, {"missing": [key]}
            parts[item] = items.get(item, 0.0) * r
            total += parts[item]
        ra = _val(inp, "rate_anchor")
        if ra is None:
            return None, {"missing": ["rate_anchor"]}
        parts["Anchor bolts"] = n * ra
        total += parts["Anchor bolts"]
        return total, {"breakdown": parts, "quantities": items}
    key = {"concrete": "RCC total", "steel": "Reinforcement total", "excavation": "Excavation"}[objective]
    return items.get(key), {"quantities": items}


def _grid(lo: float, hi: float, step: float) -> list[float]:
    n = int(math.floor((hi - lo) / step + 1e-9))
    return [round(lo + i * step, 4) for i in range(n + 1)]


def _cheapest_mesh(need: float, dmax: float, smin: float) -> Optional[tuple[float, float]]:
    """Bar (dia, spacing) per metre with the least area >= need."""
    best = None
    for d in BAR_DIAS:
        if d > dmax + 1e-9:
            continue
        for s in SPACINGS:
            if s < smin - 1e-9:
                continue
            a = 1000.0 / s * math.pi * d * d / 4
            if a >= need - 1e-9 and (best is None or a < best[0] or (abs(a - best[0]) < 1e-6 and s > best[2])):
                best = (a, d, s)
    return (best[1], best[2]) if best else None


def size_reinforcement(inp: DesignInput) -> tuple[DesignInput, list[str]]:
    """Least-steel bar choices and least anchors for the current geometry."""
    notes: list[str] = []
    cur = inp
    ids = _by_id(run_checks(cur))
    ch: dict[str, float] = {}
    f = ids.get("FTG-FLEX")
    if f and f.demand is not None and allowed(cur, "spacing") and allowed(cur, "bar_dia"):
        m = _cheapest_mesh(f.demand, _limit(cur, "bar_dia", "max", 32.0), _limit(cur, "spacing", "min", 75.0))
        if m:
            ch.update({"bar_dia": m[0], "spacing": m[1]})
        else:
            notes.append("No footing mesh within limits carries the moment")
    h = ids.get("RW-HOOP")
    if h and h.demand is not None and allowed(cur, "hoop_bar_count"):
        best = None
        # constructability: hoop bars on each face between 100 and 300 mm apart over the wall height
        clear = (_val(cur, "wall_h") or 0) - 2 * (_val(cur, "cover") or 0) / 1000
        n_max_face = int(clear / 0.100) + 1 if clear > 0 else 2
        n_min_face = max(2, math.ceil(clear / 0.300) + 1) if clear > 0 else 2
        for d in BAR_DIAS:
            if d > _limit(cur, "hoop_bar_dia", "max", 32.0) + 1e-9 or (not allowed(cur, "hoop_bar_dia") and d != _val(cur, "hoop_bar_dia")):
                continue
            a = math.pi * d * d / 4
            per_face = max(n_min_face, math.ceil(h.demand / a / 2))
            n = 2 * per_face
            if per_face <= n_max_face and n <= _limit(cur, "hoop_bar_count", "max", 400.0) and (best is None or n * a < best[0]):
                best = (n * a, d, n)
        if best:
            ch.update({"hoop_bar_dia": best[1], "hoop_bar_count": float(best[2])})
        else:
            notes.append("No hoop arrangement within limits")
    v = ids.get("RW-VERT")
    if v and v.demand is not None and allowed(cur, "vert_spacing"):
        m = _cheapest_mesh(v.demand / 2, _limit(cur, "vert_bar_dia", "max", 25.0), _limit(cur, "vert_spacing", "min", 100.0))
        if m:
            ch.update({"vert_bar_dia": m[0], "vert_spacing": m[1]})
    # anchors: least count (multiple of 4) meeting steel tension in both cases
    if (_val(cur, "n_anchors") or 0) > 0 and allowed(cur, "n_anchors"):
        cur2 = _set(cur, ch)
        for n in range(8, int(_limit(cur, "n_anchors", "max", 160.0)) + 1, 4):
            t = _set(cur2, {"n_anchors": float(n)})
            r = _by_id(run_checks(t))
            if all(r[k].numeric_pass is not False for k in ("ANCH-SEISMIC", "ANCH-WIND") if k in r):
                ch["n_anchors"] = float(n)
                break
        else:
            notes.append("Anchor steel tension cannot pass within the anchor-count limit")
    cur = _set(cur, ch) if ch else cur
    # anchor concrete: more bars next to anchors, then embedment; pull-out: larger plate
    for cid, seq in (("ANCH-CONC", ("vert_spacing", "vert_bar_dia", "anchor_embedment")), ("ANCH-PULL", ("anchor_abrg",))):
        for _ in range(40):
            r = _by_id(run_checks(cur)).get(cid)
            if r is None or r.numeric_pass is not False:
                break
            moved = False
            for var in seq:
                if not allowed(cur, var):
                    continue
                x = _val(cur, var)
                if x is None:
                    continue
                if var == "vert_spacing":
                    smaller = [s for s in SPACINGS if s < x - 1e-9 and s >= _limit(cur, var, "min", 100.0) - 1e-9]
                    if smaller:
                        cur = _set(cur, {var: max(smaller)}); moved = True; break
                elif var == "vert_bar_dia":
                    bigger = [d for d in BAR_DIAS if d > x + 1e-9 and d <= _limit(cur, var, "max", 25.0) + 1e-9]
                    if bigger:
                        cur = _set(cur, {var: min(bigger)}); moved = True; break
                else:
                    fd = FIELD_BY_KEY[var]
                    hi = min(fd.bounds[1], _limit(cur, var, "max", fd.bounds[1]))
                    if x + fd.step <= hi + 1e-9:
                        cur = _set(cur, {var: x + fd.step}); moved = True; break
            if not moved:
                notes.append(f"{cid} cannot pass within limits")
                break
    return cur, notes


def optimise(inp: DesignInput, objective: str = "cost", t_step: float = 0.1, d_step: float = 0.1,
             b_step: float = 0.05) -> dict:
    if objective == "cost" and cost(inp, "cost")[0] is None:
        objective = "concrete"
    t0, D0, b0 = _val(inp, "wall_t"), _val(inp, "footing_D"), _val(inp, "footing_b")
    inner0, wh0, hs0 = _val(inp, "inner_proj"), _val(inp, "wall_h"), _val(inp, "soil_over_footing")
    if None in (t0, D0, b0, inner0, wh0, hs0):
        return {"feasible": False, "message": "Foundation geometry inputs are incomplete", "objective": objective}

    def rng(var: str, cur: float, lo: float, step: float) -> list[float]:
        if not allowed(inp, var):
            return [cur]
        fd = FIELD_BY_KEY[var]
        hi = min(fd.bounds[1], _limit(inp, var, "max", fd.bounds[1]))
        lo = max(lo, fd.bounds[0])
        return _grid(lo, hi, step) if hi >= lo else [cur]

    t_vals = rng("wall_t", t0, 0.3, t_step)
    d_vals = rng("footing_D", D0, 0.3, d_step)
    b_hi = min(FIELD_BY_KEY["footing_b"].bounds[1], _limit(inp, "footing_b", "max", 8.0)) if allowed(inp, "footing_b") else b0
    candidates, ground_fails, explored = [], None, 0
    for t in t_vals:
        inner = inner0 - (t - t0) / 2
        if inner < 0:
            continue
        for D in d_vals:
            wall_h = wh0 + (D0 - D)          # top of wall and founding level fixed
            if wall_h <= 0.2:
                continue
            soil = max(hs0 + (D0 - D), 0.0)
            b_lo = t + inner                 # zero outer projection
            b_vals = _grid(round(math.ceil(b_lo / b_step) * b_step, 4), b_hi, b_step) if allowed(inp, "footing_b") else [b0]
            for b in b_vals:
                if b < t + inner - 1e-9:
                    continue
                trial = _set(inp, {"wall_t": t, "inner_proj": inner, "footing_D": D, "wall_h": wall_h,
                                   "soil_over_footing": soil, "footing_b": b})
                explored += 1
                checks = run_checks(trial)
                if ground_fails is None:
                    ground_fails = [{"check_id": c.check_id, "name": c.name} for c in _fails(checks, GROUND)]
                if _fails(checks, GEOMETRY):
                    continue                 # wider footing may still help
                sized, notes = size_reinforcement(trial)
                final = run_checks(sized)
                bad = [c for c in _fails(final, ()) if not c.check_id.startswith(GROUND)]
                if not bad:
                    c, info = cost(sized, objective)
                    if c is not None:
                        candidates.append({"objective_value": c, "input": sized, "info": info, "notes": notes,
                                           "t": t, "D": D, "b": b})
                break                        # narrowest passing b for this (t, D) found (or rebar can't fix it)
    if not candidates:
        return {"feasible": False, "objective": objective, "explored": explored,
                "message": "No combination of the approved design variables within your limits passes every "
                           "check that the foundation dimensions control.",
                "ground_failures": ground_fails or []}
    candidates.sort(key=lambda c: c["objective_value"])
    best = candidates[0]
    final = run_checks(best["input"])
    changes = {k: {"from": _val(inp, k), "to": _val(best["input"], k)} for k in best["input"].values
               if _val(inp, k) != _val(best["input"], k)}
    base_cost, _ = cost(inp, objective)
    return {
        "feasible": True, "objective": objective, "explored": explored, "candidates": len(candidates),
        "best_value": best["objective_value"], "baseline_value": base_cost, "changes": changes,
        "breakdown": best["info"].get("breakdown"), "quantities": best["info"].get("quantities"),
        "notes": best["notes"], "input": best["input"].model_dump(),
        "ranking": [{"wall_t": c["t"], "footing_D": c["D"], "footing_b": c["b"],
                     "value": c["objective_value"]} for c in candidates[:10]],
        "ground_failures": [{"check_id": c.check_id, "name": c.name} for c in _fails(final, GROUND)],
        "all_other_checks_pass": not [c for c in _fails(final, ()) if not c.check_id.startswith(GROUND)],
    }
