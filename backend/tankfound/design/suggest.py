"""Suggested values for failed checks.

Only fields marked ``design_variable`` in the schema may change. Soil data,
vendor loads, material properties and acceptance criteria are never touched.
Every candidate value is evaluated by re-running the real checks, so a
suggestion is only offered if the engine itself confirms it.

Where no design variable can fix a failure (tank pad bearing, settlement, SBC
consistency, sliding), the engine reports the *target* the ground or input
would have to reach, for the engineer to act on.
"""
from __future__ import annotations

import math
from typing import Iterator, Optional

from ..core.inputs import Units
from ..core.result import CheckResult, Status
from .run import Acc, DesignInput, FieldValue, Missing, check_plan, run_checks, settlement, validate_inputs, _run_one
from .schema import BAR_DIAS, FIELD_BY_KEY, SPACINGS

VARIABLES_FOR = [
    ("BRG-RW", ["footing_b"]),
    ("FTG-FLEX", ["spacing", "bar_dia", "footing_D"]),
    ("FTG-SHEAR", ["footing_D"]),
    ("OVT-ANCH", ["footing_b", "footing_D"]),
    ("UPL-GLOBAL", ["footing_b", "footing_D"]),
    ("ANCH-SEISMIC", ["n_anchors"]),
    ("ANCH-WIND", ["n_anchors"]),
    ("ANCH-J", ["n_anchors"]),
]

SUGGESTED_SOURCE = "Suggested by design engine; engineer to approve"


def _val(inp: DesignInput, k: str) -> Optional[float]:
    fv = inp.values.get(k)
    if fv is None or fv.value in (None, ""):
        return None
    try:
        return float(fv.value)
    except ValueError:
        return None


def _set(inp: DesignInput, changes: dict[str, float]) -> DesignInput:
    new = inp.model_copy(deep=True)
    for k, v in changes.items():
        new.values[k] = FieldValue(value=round(v, 6), verified=False, source=SUGGESTED_SOURCE)
    return new


def _candidates(inp: DesignInput, var: str) -> Iterator[dict[str, float]]:
    """Yield change-sets for a design variable, smallest change first."""
    cur = _val(inp, var)
    if cur is None:
        return
    fd = FIELD_BY_KEY[var]
    if var == "footing_b":
        # Widen OUTWARD only: the inner projection carries the liquid head through the pad fill,
        # so widening inward adds load about as fast as it adds area.
        lo, hi = fd.bounds or (cur, cur)
        n = 1
        while cur + n * fd.step <= hi + 1e-9:
            yield {"footing_b": cur + n * fd.step}
            n += 1
    elif var == "footing_D":
        wall_h, soil = _val(inp, "wall_h"), _val(inp, "soil_over_footing")
        if wall_h is None or soil is None:
            return
        n = 1
        while cur + n * fd.step <= fd.bounds[1] + 1e-9:
            d = n * fd.step
            if wall_h - d <= 0.1:
                return
            # founding level and top of concrete stay fixed: wall and soil cover shorten
            yield {"footing_D": cur + d, "wall_h": wall_h - d, "soil_over_footing": max(soil - d, 0.0)}
            n += 1
    elif var == "spacing":
        for s in SPACINGS:
            if s < cur - 1e-9:
                yield {"spacing": s}
    elif var == "bar_dia":
        for dia in BAR_DIAS:
            if dia > cur + 1e-9:
                yield {"bar_dia": dia}
    elif var == "n_anchors":
        start = int(cur) + 4 if cur > 0 else 8
        for n in range(start - start % 4, int(fd.bounds[1]) + 1, 4):
            if n > cur:
                yield {"n_anchors": float(n)}


def _check_only(inp: DesignInput, check_id: str) -> Optional[CheckResult]:
    errors = validate_inputs(inp)
    for cid, name, fn in check_plan(inp):
        if cid == check_id:
            return _run_one(inp, errors, cid, name, fn)
    return None


def _search(inp: DesignInput, check_id: str, var: str) -> Optional[dict]:
    for changes in _candidates(inp, var):
        trial = _set(inp, changes)
        r = _check_only(trial, check_id)
        if r is None:
            return None
        if r.numeric_pass:
            others = run_checks(trial)
            return {
                "variable": var, "label": FIELD_BY_KEY[var].label, "unit": FIELD_BY_KEY[var].unit,
                "from": _val(inp, var), "to": changes[var], "changes": changes,
                "check_after": {"demand": r.demand, "capacity": r.capacity, "utilisation": r.utilisation},
                "still_failing": [c.check_id for c in others if c.status is Status.FAIL],
            }
    return None


def _round_up(x: float, step: float) -> float:
    return math.ceil(x / step) * step


def _targets(inp: DesignInput, c: CheckResult) -> list[str]:
    """What the ground / inputs would need, where no design variable helps."""
    errs = validate_inputs(inp)
    a = Acc(inp, errs)
    out = []
    try:
        if c.check_id.startswith("BRG-RW"):
            inc = 1.0
            if "SEISMIC" in c.check_id:
                inc = a.v("seismic_bearing_increase")
            elif "HYDRO" in c.check_id:
                inc = a.v("hydro_bearing_increase")
            need = (c.demand - a.v("gamma_soil") * a.v("Df")) / inc
            out.append(f"With the current footing, the soil under the ringwall would need a net allowable bearing of "
                       f"at least {_round_up(need, 5):.0f} kPa (now {a.v('sbc_net'):.0f} kPa).")
        elif c.check_id.startswith("BRG-PAD"):
            D = a.v("D")
            W = Units.tonne_to_kN(a.v("operating_t" if "OPERATING" in c.check_id else "hydrotest_t"))
            inc = a.v("hydro_bearing_increase") if "HYDRO" in c.check_id else 1.0
            need = (W / (math.pi / 4 * D ** 2) - a.v("gamma_soil") * a.v("pad_Df")) / inc
            out.append(f"Ground under the tank pad needs a net allowable bearing of at least "
                       f"{_round_up(need, 5):.0f} kPa (now {a.v('sbc_net'):.0f} kPa). Specify this as the target "
                       f"for ground improvement, or carry the tank on piles.")
        elif c.check_id.startswith("SET"):
            s = settlement(a)
            key = {"SET-CENTRE": ("centre", "limit_centre"), "SET-EDGE": ("edge", "limit_edge")}.get(c.check_id)
            if key:
                val, lim = s[key[0]], a.v(key[1])
                out.append(f"Predicted {key[0]} settlement {val:.0f} mm must come down to {lim:.0f} mm: a reduction "
                           f"of {val - lim:.0f} mm ({val / lim:.1f} times the limit). Immediate part {s['imm_c' if key[0] == 'centre' else 'imm_e']:.0f} mm, "
                           f"consolidation part {s['cons_c' if key[0] == 'centre' else 'cons_e']:.0f} mm.")
                if s["imm_c"] > 0:
                    need_E = a.v("Es") * (s["imm_c"] / max(lim - (s["cons_c"] if key[0] == "centre" else s["cons_e"]), 1e-6))
                    if lim > (s["cons_c"] if key[0] == "centre" else s["cons_e"]):
                        out.append(f"If consolidation were unchanged, the improved ground would need an equivalent "
                                   f"modulus of about {_round_up(need_E / 1000, 1):.0f} MPa (now {a.v('Es') / 1000:.0f} MPa).")
                    else:
                        out.append("Consolidation alone exceeds the limit: the compressible layer has to be "
                                   "treated (preloading with drains, replacement or piles).")
            else:
                out.append(f"Differential settlement {c.demand:.0f} mm must come down to {c.capacity:.0f} mm.")
        elif c.check_id == "BRG-SBC-SUPPORT":
            from ..modules import bearing as brg
            target = a.v("sbc_net")
            phi_need = None
            for i in range(0, 451):
                phi = i / 10
                r = brg.is6403_strip(a.v("footing_b"), a.v("Df"), a.v("gamma_soil"), a.v("cohesion"), phi,
                                     a.v("shear_mode"), a.v("fs_bearing"))
                if r.q_ns >= target:
                    phi_need = phi
                    break
            if phi_need is not None:
                out.append(f"With c = {a.v('cohesion')} kPa, the founding soil would need phi >= {phi_need:.1f} deg "
                           f"to support {target:.0f} kPa (stated phi = {a.v('phi')} deg). Confirm the governing "
                           f"parameters or the improved-ground SBC with the geotechnical engineer.")
            out.append(f"With the stated soil parameters the supported net SBC is {c.capacity:.0f} kPa.")
        elif c.check_id == "SEIS-SLIDE":
            mu_need = a.v("mu") * c.demand / c.capacity
            out.append(f"Friction alone would need mu >= {mu_need:.2f} (stated {a.v('mu')}). Do not raise mu "
                       f"without test data; provide shear keys or anchors designed for shear.")
    except (Missing, ValueError, ArithmeticError, TypeError, KeyError):
        pass
    return out


def suggest(inp: DesignInput) -> list[dict]:
    out = []
    for c in run_checks(inp):
        if c.status is not Status.FAIL:
            continue
        variables = next((v for p, v in VARIABLES_FOR if c.check_id.startswith(p)), [])
        options = [o for o in (_search(inp, c.check_id, v) for v in variables) if o]
        out.append({"check_id": c.check_id, "name": c.name, "options": options, "targets": _targets(inp, c),
                    "no_design_variable": not variables,
                    "message": "" if options or not variables else
                    "No value within the approved range of the design variables makes this check pass."})
    return out


def auto_design(inp: DesignInput, max_rounds: int = 12) -> dict:
    """Apply the smallest passing change for each failed check, repeat until
    nothing more can be fixed. Returns the changed inputs and what still fails."""
    cur = inp
    history = []
    for _ in range(max_rounds):
        changed = False
        for item in suggest(cur):
            if item["options"]:
                opt = item["options"][0]
                cur = _set(cur, opt["changes"])
                history.append({"check_id": item["check_id"], "variable": opt["variable"],
                                "from": opt["from"], "to": opt["to"]})
                changed = True
                break
        if not changed:
            break
    final = run_checks(cur)
    diff = {k: {"from": _val(inp, k), "to": _val(cur, k)} for k in cur.values
            if _val(inp, k) != _val(cur, k)}
    remaining = [c for c in final if c.status is Status.FAIL]
    rec = []
    ground = [c.check_id for c in remaining if c.check_id.startswith(("BRG-PAD", "SET", "BRG-SBC", "BRG-RW"))]
    if ground:
        rec.append("The remaining failures are governed by the ground, not by the ringwall dimensions. A ringwall on "
                   "the existing ground is not feasible. Options: improve the ground to the targets shown for each "
                   "check and rerun with the improved-ground parameters, or select a piled ringwall / piled raft.")
    wide = diff.get("footing_b")
    if wide and wide["to"] and wide["to"] > 4.0:
        rec.append(f"The footing width reached {wide['to']:.2f} m. Check constructability; a raft or ground "
                   "improvement is usually more economical than a very wide strip.")
    return {"changes": diff, "history": history, "input": cur.model_dump(), "recommendations": rec,
            "remaining_failures": [{"check_id": c.check_id, "name": c.name} for c in remaining]}
