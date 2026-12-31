"""Safe-option advisor: ask the key questions, try every foundation method, recommend the safe ones.

The advisor never supplies soil, load, pile-capacity or code values. Everything the checks need
comes from the engineer's answers (or values already entered). What the advisor does set:
  * trial starting values for DESIGN VARIABLES (sizes, bars, pile count / spacing) - the optimiser
    then searches them inside the search limits;
  * a few detailing choices it labels as trial values (footing inner projection, stirrup size / legs,
    pile edge distance) - the engineer can change them;
  * capacity-increase factors left empty are taken as 1.0 (no increase), which is conservative.
Each method is then optimised and fully re-checked. A method is called SAFE only when every check
passes on the numbers with no check left unrun (the plate-load-test confirmation of an improved-ground
SBC is reported as a condition, not a blocker).
"""
from __future__ import annotations

import math
import time
from typing import Optional

from .optimise import RESERVE_CAP, RESERVE_PREFIXES, optimise, over_reserve

SOIL = ("BRG-PAD", "SET-", "BRG-SBC", "PILE-SET")         # the ground itself: sizes cannot fix these
from .run import DesignInput, FieldValue, run_checks
from .suggest import suggest
from .schema import FIELD_BY_KEY, METHODS, SEARCH_LIMITS

ADVISOR_SOURCE = "Advisor answer"
TRIAL = "Advisor trial value (design variable or detailing choice; change if needed)"

# question groups: (key, title, intro, [(field key, question, needed_for)])
# needed_for: "all", a method key list, or "optional"
ALL = "all"
PILED = ["piled_ringwall", "piled_raft"]
QUESTIONS = [
    ("tank", "Tank and vendor loads", "From the tank GA / mechanical data sheet.", [
        ("D", "Tank diameter", ALL), ("H_shell", "Shell height", ALL),
        ("HL", "Maximum design liquid height", ALL), ("rho", "Design liquid density", ALL),
        ("HL_hydro", "Hydrotest water height", ALL), ("design_pressure", "Design internal pressure", ALL),
        ("empty_t", "Empty weight", ALL), ("operating_t", "Operating weight", ALL),
        ("hydrotest_t", "Hydrotest weight", ALL), ("uplift_mds", "Design uplift (MDS / tender)", ALL),
        ("uplift_vendor", "Total uplift force as per vendor report (the higher of this and the tender value is used)", "optional"),
        ("roof_type", "Roof type", ALL), ("roof_weight", "Roof weight including structure", ALL),
        ("roof_cg", "Roof centre of gravity above the shell base", ALL),
        ("bottom_plate_dia", "Bottom plate outer diameter", ALL), ("bottom_plate_t", "Bottom plate thickness", ALL),
        ("annular_t", "Annular / bottom plate thickness under the shell", ALL),
        ("annular_Fy", "Annular plate yield strength", ALL), ("steel_gamma", "Steel unit weight", ALL),
        ("E_steel", "Steel modulus", ALL),
        ("wind_moment", "Vendor wind moment (leave empty to compute from IS 875)", "optional"),
        ("wind_shear", "Vendor wind shear (leave empty to compute from IS 875)", "optional"),
        ("seismic_moment_vendor", "Vendor seismic moment (for comparison)", "optional"),
    ]),
    ("site", "Seismic and wind", "From the design basis (IS 1893 / API 650 Annex E, IS 875 Part 3).", [
        ("Ai", "Impulsive spectral acceleration Ai", ALL), ("Ac", "Convective spectral acceleration Ac", ALL),
        ("Av", "Vertical acceleration Av", ALL), ("Ci", "Coefficient Ci (API Fig. E-1, only for the impulsive period)", "optional"),
        ("Vb", "Basic wind speed", ALL), ("k1", "Risk coefficient k1", ALL), ("k2", "Terrain factor k2", ALL),
        ("k3", "Topography factor k3", ALL), ("k4", "Cyclonic importance factor k4", ALL),
        ("Kd", "Wind directionality factor Kd", ALL), ("Ka", "Area averaging factor Ka", ALL),
        ("Kc", "Combination factor Kc", ALL), ("Cf", "Force coefficient Cf", ALL),
    ]),
    ("soil", "Soil", "From the geotechnical report.", [
        ("sbc_net", "Net allowable bearing capacity (SBC)", ALL),
        ("sbc_basis", "Is that SBC for natural ground or improved ground?", ALL),
        ("gamma_soil", "Soil unit weight", ALL), ("gamma_sat", "Saturated soil unit weight", ALL),
        ("cohesion", "Cohesion c of the founding stratum", ALL), ("phi", "Friction angle of the founding stratum", ALL),
        ("shear_mode", "Shear failure mode (IS 6403)", ALL), ("fs_bearing", "Factor of safety on ultimate bearing", ALL),
        ("Es", "Soil elastic modulus for immediate settlement", ALL), ("nu", "Soil Poisson's ratio", ALL),
        ("gwt_depth", "Design groundwater depth below FGL", ALL), ("mu", "Base friction coefficient", ALL),
        ("ks", "Modulus of subgrade reaction ks (raft; leave empty to use the conservative rigid raft model)", "optional"),
    ]),
    ("piles", "Piles (only if piles are possible on this site)",
     "From the geotechnical report / pile load tests. Leave empty to skip the piled options.", [
        ("pile_dia", "Pile diameter", PILED), ("pile_length", "Pile length below cut-off", PILED),
        ("pile_comp", "Safe compression capacity per pile", PILED),
        ("pile_tension", "Safe tension capacity per pile", PILED),
        ("pile_lateral", "Safe lateral capacity per pile", PILED),
        ("pile_settlement", "Pile settlement at safe load (load test)", PILED),
        ("pile_increase", "Pile capacity increase for seismic / wind (empty = no increase)", "optional"),
    ]),
    ("build", "Levels, materials and anchors", "From the project specification and the tank GA.", [
        ("Df", "Founding depth below FGL", ALL), ("pad_Df", "Tank pad founding depth below FGL", ALL),
        ("fck", "Concrete grade fck", ALL), ("fy", "Reinforcement grade fy", ALL), ("cover", "Clear cover", ALL),
        ("gamma_c", "Concrete unit weight", ALL),
        ("nu_c", "Concrete Poisson's ratio (raft bending)", ["raft"]),
        ("K_lateral", "Lateral pressure coefficient on the ringwall", ["ringwall_strip", "ringwall", "piled_ringwall"]),
        ("rw_tension_basis", "Ringwall hoop design basis", ["ringwall_strip", "ringwall", "piled_ringwall"]),
        ("sigma_ct_allow", "Permissible direct tension in concrete (IS 3370)", ["ringwall_strip", "ringwall", "piled_ringwall"]),
        ("bolt_circle", "Anchor bolt circle diameter", ALL), ("anchor_dia", "Anchor bolt diameter", ALL),
        ("anchor_allow", "Allowable tension per anchor (bolt spec)", ALL),
        ("concrete_condition", "Concrete at anchors cracked or uncracked (ACI 318)", ALL),
        ("lf_anchor", "Load factor on anchor tension for ACI 318", ALL),
    ]),
    ("criteria", "Acceptance criteria", "From the tender / design basis.", [
        ("limit_centre", "Settlement limit at the centre", ALL), ("limit_edge", "Settlement limit at the edge", ALL),
        ("limit_diff", "Differential settlement limit", ALL),
        ("lf_static", "Load factor DL + LL (IS 456)", ALL), ("lf_seismic", "Load factor DL + LL + EL (IS 456)", ALL),
        ("seismic_bearing_increase", "Bearing increase for seismic (empty = no increase)", "optional"),
        ("hydro_bearing_increase", "Bearing increase for hydrotest (empty = no increase)", "optional"),
        ("fs_overturning", "Required overturning ratio (API 650 E.6.2.3)", ALL),
        ("fs_uplift", "Required factor against uplift", ALL),
        ("fs_wind_sliding", "Required factor against wind sliding", ALL),
    ]),
]
EXTRA_QUESTIONS = [("top_above_fgl", "Top of ringwall / tank pad above FGL", "m")]

ADVISED = ["ringwall_strip", "ringwall", "raft", "piled_ringwall", "piled_raft"]
NO_INCREASE = ("seismic_bearing_increase", "hydro_bearing_increase", "pile_increase")


def questions() -> list[dict]:
    out = []
    for key, title, intro, items in QUESTIONS:
        out.append({"key": key, "title": title, "intro": intro, "items": [
            {"key": k, "question": q, "needed_for": n, "unit": FIELD_BY_KEY[k].unit, "kind": FIELD_BY_KEY[k].kind,
             "choices": list(FIELD_BY_KEY[k].choices)} for k, q, n in items]})
    out[-2]["items"].insert(0, {"key": "top_above_fgl", "question": "Top of ringwall / tank pad above FGL",
                                "needed_for": ALL, "unit": "m", "kind": "nonneg", "choices": []})
    return out


def _val(inp: DesignInput, k: str):
    fv = inp.values.get(k)
    return None if fv is None or fv.value in (None, "") else fv.value


def _num(inp: DesignInput, k: str) -> Optional[float]:
    v = _val(inp, k)
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def default_top(inp: DesignInput) -> Optional[float]:
    """Top of ringwall above FGL implied by the values already entered."""
    wh, df = _num(inp, "wall_h"), _num(inp, "Df")
    if wh is None or df is None:
        return None
    if inp.meta.method == "ringwall_strip":
        fd = _num(inp, "footing_D")
        return None if fd is None else round(wh + fd - df, 3)
    if inp.meta.method in ("ringwall", "piled_ringwall"):
        return round(wh - df, 3)
    return None


def unanswered(inp: DesignInput, top: Optional[float], method: Optional[str] = None) -> list[str]:
    """Questions that must be answered (for one method, or for every method when None)."""
    miss = []
    if top is None and (method is None or method in ("ringwall_strip", "ringwall", "piled_ringwall")):
        miss.append("top_above_fgl")
    natural = str(_val(inp, "sbc_basis") or "natural") == "natural"
    for _, _, _, items in QUESTIONS:
        for k, _, need in items:
            if need == "optional":
                continue
            if k in ("cohesion", "phi", "shear_mode") and not natural:
                continue                      # only the IS 6403 check of a natural-ground SBC uses these
            if need == ALL or (method is not None and method in need):
                if _val(inp, k) is None:
                    miss.append(k)
    return miss


def _trial(inp: DesignInput, method: str, top: Optional[float]) -> DesignInput:
    d = inp.model_dump()
    same = inp.meta.method == method        # the engineer's own sizes are kept as the starting point
    d["meta"]["method"] = method
    vals = d["values"]

    def put(k, v, src=TRIAL, force=False):
        cur = vals.get(k)
        if (force and not same) or cur is None or cur.get("value") in (None, ""):
            vals[k] = {"value": v, "verified": False, "source": src}

    df = _num(inp, "Df") or 1.0
    for k in NO_INCREASE:
        put(k, 1.0, "Advisor: no capacity increase (conservative; enter a documented value to use one)")
    from .standards import STANDARD_ANCHORS
    put("n_anchors", float(STANDARD_ANCHORS), f"Company standard: {STANDARD_ANCHORS} anchor bolts per tank (fixed)")
    put("anchor_embedment", 0.5)
    put("anchor_abrg", 15000)
    for k, v in (("hoop_bar_dia", 20), ("hoop_bar_count", 20), ("vert_bar_dia", 12), ("vert_spacing", 150)):
        put(k, v)
    if method == "ringwall_strip":
        fd = 0.5
        put("wall_t", 0.6, force=True)
        put("footing_b", 2.0, force=True)
        put("footing_D", fd, force=True)
        put("inner_proj", 0.5)
        put("soil_over_footing", round(max(df - fd, 0.0), 3), force=True)
        put("wall_h", round(top + df - fd, 3), "Advisor: top of ringwall above FGL + Df - footing thickness", force=True)
        for k, v in (("bar_dia", 16), ("spacing", 150), ("dist_bar_dia", 12), ("dist_spacing", 200)):
            put(k, v)
    elif method in ("ringwall", "piled_ringwall"):
        put("wall_t", 0.6, force=True)
        put("wall_h", round(top + df, 3), "Advisor: top of ringwall above FGL + Df", force=True)
    if method in ("raft", "piled_raft"):
        put("raft_t", 0.6, force=True)
        put("raft_proj", 0.5 if method == "raft" else 1.0, force=True)
        put("raft_Df", df, "Advisor: founding depth Df", force=True)
        for k in ("raft_bot", "raft_top"):
            put(k + "_dia", 16)
            put(k + "_spacing", 150)
        if method == "raft":
            put("raft_model", "flexible (Winkler)" if _num(inp, "ks") else "rigid (IS 2950)",
                "Advisor: Winkler plate when ks is given, otherwise the conservative rigid model", force=True)
    if method == "piled_ringwall":
        put("n_piles", 24, force=True)
        for k, v in (("beam_bot_n", 6), ("beam_bot_dia", 20), ("beam_top_n", 6), ("beam_top_dia", 20),
                     ("stirrup_dia", 10), ("stirrup_legs", 4), ("stirrup_spacing", 150)):
            put(k, v)
    if method == "piled_raft":
        dp = _num(inp, "pile_dia") or 0.6
        put("pile_spacing", round(3 * dp, 1), force=True)
        put("pile_edge", round(1.5 * dp, 2))
    # every design variable of this method may move, inside the default search limits
    lim = d["meta"].setdefault("limits", {})
    for k, which, default in SEARCH_LIMITS:
        f = FIELD_BY_KEY[k]
        if f.methods and method not in f.methods:
            continue
        cur = dict(lim.get(k) or {})
        from .suggest import LOCKED_BY_DEFAULT
        cur.setdefault("allowed", k not in LOCKED_BY_DEFAULT)   # a locked variable stays locked
        cur.setdefault(which, default)
        lim[k] = cur
    d["meta"]["method_notes"] = (f"Advisor trial for {method}. " + (d["meta"].get("method_notes") or "")).strip()
    return DesignInput.model_validate(d)


def _fail(c) -> bool:
    """A failing check, or (with a safety reserve asked for) a pass that uses more of its limit than the reserve allows."""
    return c.status.value == "FAIL" or over_reserve(c)


def _margin(checks) -> dict:
    """Largest share of its limit used by any structural or ground check, and which check that is."""
    worst, name = 0.0, ""
    for c in checks:
        if c.check_id.startswith(RESERVE_PREFIXES) and c.status.value in ("PASS", "FAIL") and c.utilisation is not None:
            if c.utilisation > worst:
                worst, name = c.utilisation, c.name
    return {"max_util": round(worst, 4), "governing": name, "reserve_pct": round((1 - worst) * 100, 1)}


def _blocking_nc(checks) -> list:
    return [c for c in checks if c.status.value == "NOT_CHECKED" and not c.check_id.startswith("SITE-")
            and not (c.check_id == "BRG-SBC-SUPPORT" and not any(m.startswith("error:") for m in c.missing_inputs)
                     and any(("plate load test" in m or "soil investigation" in m or "(optional)" in m)
                             for m in c.missing_inputs))]


def _fixes(inp: DesignInput) -> list[dict]:
    """Every failing check with the fix: the value of a design variable that makes it pass, or the value the
    ground / input has to reach when no design variable can."""
    out = []
    for sg in suggest(inp):
        fix = {"check_id": sg["check_id"], "name": sg["name"], "values": [], "targets": list(sg.get("targets") or [])}
        for o in sg.get("options") or []:
            fix["values"].append({"variable": o["variable"], "label": o.get("label", o["variable"]), "unit": o.get("unit", ""),
                                  "from": o.get("from"), "to": o.get("to"),
                                  "utilisation_after": (o.get("check_after") or {}).get("utilisation")})
        if not fix["values"] and not fix["targets"] and sg.get("message"):
            fix["targets"].append(sg["message"])
        out.append(fix)
    return out


def _improved(trial: DesignInput, objective: str) -> Optional[dict]:
    """Smallest improved-ground net SBC (10 kPa steps) at which this method can be sized.

    The structure keeps its type; the ground under the tank is improved. Settlement after improvement cannot be
    computed from the untreated soil data, so it becomes a performance target for the improvement.
    Bisection with a coarse search grid, then one full search at the target found."""
    checks = run_checks(trial)
    sbc = _num(trial, "sbc_net") or 0.0
    start = sbc
    for c in checks:
        if c.check_id.startswith("BRG-PAD") and _fail(c) and c.capacity:
            cap_r = RESERVE_CAP.get() or 1.0
            start = max(start, sbc + (c.demand / cap_r - c.capacity))   # capacity = SBC + overburden allowance
    lo, hi = int(math.ceil(start / 10.0 - 1e-9)), max(50, int(math.ceil(start / 10.0 - 1e-9)))   # 10 kPa units
    strip = trial.meta.method == "ringwall_strip"

    def at(t10: int, coarse: bool):
        d = trial.model_dump()
        if t10 * 10 > sbc + 1e-6:
            d["values"]["sbc_net"] = {"value": float(t10 * 10), "verified": False,
                                      "source": "Advisor: ground-improvement target (net SBC after improvement)"}
            d["values"]["sbc_basis"] = {"value": "improved", "verified": False,
                                        "source": "Advisor: ground improvement under the tank and ringwall"}
        t2 = DesignInput.model_validate(d)
        r = optimise(t2, objective, t_step=0.2, d_step=0.2, b_step=0.25) if (coarse and strip) else optimise(t2, objective)
        if not r.get("feasible"):
            return None
        final = run_checks(DesignInput.model_validate(r["input"]))
        fails = [c for c in final if _fail(c)]
        ok = all(c.check_id.startswith("SET-") or c.check_id in ("WIND-SLIDE", "SEIS-SLIDE") for c in fails)
        return {"sbc": max(float(t10 * 10), sbc), "result": r, "final": final, "fails": fails} if ok else None

    if lo > hi or at(hi, True) is None:
        return None
    while lo < hi:                                               # smallest feasible target
        mid = (lo + hi) // 2
        if at(mid, True) is not None:
            hi = mid
        else:
            lo = mid + 1
    coarse = at(hi, True)
    if not strip:
        return coarse
    # full-resolution sizing at the target, searched around the coarse result
    best = coarse["result"]["input"]["values"]
    d = trial.model_dump()
    lim = d["meta"].setdefault("limits", {})
    for k, step in (("wall_t", 0.2), ("footing_D", 0.2), ("footing_b", 0.25)):
        v = best[k]["value"]
        cur = dict(lim.get(k) or {})
        top = float(cur.get("max") or 1e9)
        cur.update(allowed=True, min=round(max(v - step, 0.0), 3), max=round(min(v + step, top), 3))
        lim[k] = cur
    trial = DesignInput.model_validate(d)
    fine = at(hi, False)
    if fine and fine["result"].get("best_value", 1e30) <= coarse["result"].get("best_value", 1e30):
        return fine
    return coarse


IMPROVABLE = ("ringwall_strip", "ringwall", "raft")


def _settlement_factor(best: DesignInput) -> Optional[tuple[float, DesignInput, list]]:
    """Smallest settlement improvement factor n (0.5 steps, up to 10) that brings the computed settlements within the
    limits: compressibility (Cc, Cr) divided by n and stiffness (Es) multiplied by n in the improved soil, as for
    stone columns or rigid inclusions. Returns (n, improved input, checks)."""
    base = best.model_dump()

    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    for i in range(0, 19):
        n = 1.0 + 0.5 * i
        d = {**base, "values": dict(base["values"]), "soil_layers": dict(base["soil_layers"])}
        rows = []
        for r in base["soil_layers"].get("rows") or []:
            r = dict(r)
            for k in ("Cc", "Cr"):
                if num(r.get(k)) is not None:
                    r[k] = round(num(r[k]) / n, 4)
            if num(r.get("Es")) is not None:
                r["Es"] = round(num(r["Es"]) * n, 1)
            rows.append(r)
        src = (f"Ground improvement performance target: settlement improvement factor n = {n:g} "
               "(Cc and Cr divided by n, Es multiplied by n), to be achieved by the specialist contractor and proven "
               "by load tests")
        if n > 1.0:
            d["soil_layers"] = {**base["soil_layers"], "rows": rows, "source": src}
            es = num((base["values"].get("Es") or {}).get("value"))
            if es is not None:
                d["values"]["Es"] = {"value": round(es * n, 1), "verified": False, "source": src}
        cand = DesignInput.model_validate(d)
        checks = run_checks(cand)
        if all(not _fail(c) for c in checks if c.check_id.startswith("SET-")):
            return n, cand, checks
    return None


def _apply_improved(opt: dict, trial: DesignInput, objective: str) -> None:
    """Keep this foundation type: size it on improved ground and state the improvement targets."""
    imp = _improved(trial, objective)
    if not imp:
        return
    r = imp["result"]
    best = DesignInput.model_validate(r["input"])
    lim = {k: _num(best, k) for k in ("limit_centre", "limit_edge", "limit_diff")}
    untreated = [c for c in imp["final"] if c.check_id.startswith("SET-") and c.demand is not None]
    sf = _settlement_factor(best)
    final, n = imp["final"], 1.0
    if sf:
        n, best, final = sf
    sliding = [c for c in final if _fail(c) and c.check_id in ("WIND-SLIDE", "SEIS-SLIDE")]
    left = [c for c in final if _fail(c) and c.check_id not in ("WIND-SLIDE", "SEIS-SLIDE")]
    sbc_now = _num(trial, "sbc_net") or 0.0
    conds = ([f"Improve the ground under the tank and ringwall to a net SBC of at least {imp['sbc']:.0f} kPa "
              f"(now {sbc_now:.0f} kPa), proven by plate load tests (IS 1888)"] if imp["sbc"] > sbc_now + 1e-6 else
             [f"The bearing capacity is enough as it is ({sbc_now:.0f} kPa): the improvement is needed only to reduce settlement"])
    if sf and n > 1.0:
        conds.append(f"Settlement improvement factor of at least {n:g} in the improved soil (compressibility / {n:g}, "
                     f"stiffness x {n:g}); settlements then {', '.join(f'{c.demand:.0f}' for c in final if c.check_id.startswith('SET-') and c.demand is not None)} mm "
                     f"against {lim['limit_centre']:.0f} / {lim['limit_edge']:.0f} / {lim['limit_diff']:.0f} mm"
                     + (f" (untreated soil: {', '.join(f'{c.demand:.0f}' for c in untreated)} mm)" if untreated else ""))
    elif not sf:
        conds.append(f"Settlement after improvement must stay within {lim['limit_centre']:.0f} mm at the centre, "
                     f"{lim['limit_edge']:.0f} mm at the edge and {lim['limit_diff']:.0f} mm differential: "
                     "a factor of 10 on the soil compressibility is not enough, so preloading is needed as well")
    conds += [f"{c.name}: {c.demand:.3g} vs {c.capacity:.3g}: design the anchors for shear or add a shear key" for c in sliding]
    conds += [f"{c.name}: {'; '.join(c.missing_inputs)}" for c in final if c.check_id.startswith("SITE-")]
    imp_data = {"sbc_net": imp["sbc"], "sbc_now": sbc_now, "settlement_factor": n if sf else None,
                "settlement_centre": lim["limit_centre"], "settlement_edge": lim["limit_edge"],
                "settlement_diff": lim["limit_diff"]}
    best_d = best.model_dump()
    best_d["meta"]["improvement"] = imp_data
    opt.update(
        status="improve" if not left else "ground",
        headline="Works with ground improvement under the tank (same foundation type)",
        cost=r.get("best_value"), objective=r.get("objective"), input=best_d,
        breakdown=r.get("breakdown"), unpriced=r.get("unpriced") or [], quantities=r.get("quantities"),
        dims={k: v["to"] for k, v in (r.get("changes") or {}).items() if k in FIELD_BY_KEY
              and FIELD_BY_KEY[k].design_variable},
        counts={s: sum(1 for c in final if c.status.value == s) for s in ("PASS", "FAIL", "NOT_CHECKED")},
        improvement=imp_data,
        conditions=conds,
    )
    opt["reasons"] = [f"On the present ground: {x}" for x in opt.get("reasons", []) if x][:4]
    opt["fixes"] = _fixes(best)                                    # what is left on improved ground


def advise(inp: DesignInput, top_above_fgl: Optional[float] = None, objective: str = "cost",
           improvement: bool = True, reserve_pct: Optional[float] = None) -> dict:
    """reserve_pct: safety reserve asked for (e.g. 15 means every structural and ground check may use at most 85 % of
    its limit); None or 0 = design to the code limits."""
    if reserve_pct:
        token = RESERVE_CAP.set(1.0 - float(reserve_pct) / 100.0)
        try:
            r = advise(inp, top_above_fgl, objective, improvement, None)
        finally:
            RESERVE_CAP.reset(token)
        r["reserve_pct"] = float(reserve_pct)
        return r
    t0 = time.time()
    top = top_above_fgl if top_above_fgl is not None else default_top(inp)
    common = unanswered(inp, top)
    labels = {m.key: m.label for m in METHODS}
    if [k for k in common if k != "top_above_fgl"]:
        return {"ready": False, "missing": common, "options": [], "recommendation": None,
                "message": "Answer the questions marked as needed before the options can be compared."}
    options = []
    for m in ADVISED:
        miss = unanswered(inp, top, m)
        opt = {"method": m, "label": labels[m]}
        if miss:
            opt.update(status="inputs", headline="Needs more input", missing=miss,
                       reasons=["Answer: " + ", ".join(FIELD_BY_KEY[k].label if k in FIELD_BY_KEY else
                                                       "Top of ringwall above FGL" for k in miss)])
            options.append(opt)
            continue
        trial = _trial(inp, m, top)
        r = optimise(trial, objective)
        if not r.get("feasible"):
            checks = run_checks(trial)
            nc = _blocking_nc(checks)
            if nc and not r.get("ground_failures"):
                opt.update(status="inputs", headline="Needs more input",
                           missing=sorted({x for c in nc for x in c.missing_inputs}),
                           reasons=[f"{c.name}: {'; '.join(c.missing_inputs)}" for c in nc][:6])
            else:
                fails = [c for c in checks if _fail(c)]
                soil = [c for c in fails if c.check_id.startswith(SOIL)]
                fails = soil + [c for c in fails if c not in soil]
                opt["fixes"] = _fixes(trial)
                opt.update(status="ground" if soil else "no",
                           headline="Not possible on this ground" if soil else "No safe design within your search limits",
                           reasons=[f"{c.name}: {c.demand:.4g} vs limit {c.capacity:.4g} {c.unit}" for c in fails[:6]]
                           + [r.get("message", "")])
                if soil and m in IMPROVABLE and improvement:
                    _apply_improved(opt, trial, objective)
            options.append(opt)
            continue
        best = DesignInput.model_validate(r["input"])
        final = run_checks(best)
        fails = [c for c in final if _fail(c)]
        nc = _blocking_nc(final)
        ground = [c for c in fails if c.check_id.startswith(SOIL)]
        cond = [c for c in final if c.status.value == "NOT_CHECKED" and c not in nc]
        key_dims = {k: v["to"] for k, v in (r.get("changes") or {}).items() if k in FIELD_BY_KEY
                    and FIELD_BY_KEY[k].design_variable}
        opt.update(cost=r.get("best_value"), objective=r.get("objective"), input=r["input"], dims=key_dims,
                   breakdown=r.get("breakdown"), unpriced=r.get("unpriced") or [], quantities=r.get("quantities"),
                   counts={s: sum(1 for c in final if c.status.value == s) for s in ("PASS", "FAIL", "NOT_CHECKED")},
                   conditions=[f"{c.name}: {'; '.join(c.missing_inputs)}" for c in cond])
        if m == "raft" and str(_val(best, "raft_model")).startswith("rigid"):
            opt["conditions"].append("Raft bending by the rigid model (no ks given): conservative; enter ks from the "
                                     "geotech report for a leaner raft")
        if not fails and not nc:
            opt.update(status="safe", headline="Safe: every check passes", reasons=[])
        elif nc and not fails:
            opt.update(status="inputs", headline="Needs more input",
                       missing=sorted({x for c in nc for x in c.missing_inputs}),
                       reasons=[f"{c.name}: {'; '.join(c.missing_inputs)}" for c in nc][:6])
        elif all(c.check_id in ("WIND-SLIDE", "SEIS-SLIDE") for c in fails):
            opt.update(status="tank", headline="Foundation is safe; the tank must be held against sliding",
                       reasons=[f"{c.name}: {c.demand:.4g} vs limit {c.capacity:.4g} {c.unit}" for c in fails])
        elif ground:
            opt.update(status="ground", headline="Structure works, but the ground does not",
                       reasons=[f"{c.name}: {c.demand:.4g} vs limit {c.capacity:.4g} {c.unit}" for c in
                                ground + [c for c in fails if c not in ground]])
        else:
            opt.update(status="no", headline="Fails a check that foundation sizes cannot fix",
                       reasons=[f"{c.name}: {c.demand:.4g} vs limit {c.capacity:.4g} {c.unit}" for c in fails[:6]])
        if fails:
            opt["fixes"] = _fixes(best)
        if opt["status"] == "ground" and m in IMPROVABLE and improvement:
            _apply_improved(opt, trial, objective)
        if any(c.check_id in ("WIND-SLIDE", "SEIS-SLIDE") for c in fails):
            opt["reasons"].append("Tank sliding on its foundation by friction alone is not enough: the anchor bolts "
                                  "in shear or a shear key must be checked (not part of these checks)")
        options.append(opt)
    for o in options:
        if o.get("input") and o["status"] in ("safe", "tank", "improve"):
            try:
                o.update(_margin(run_checks(DesignInput.model_validate(o["input"]))))
            except Exception:
                pass
    cap = RESERVE_CAP.get()
    if cap is not None:
        for o in options:
            if o["status"] in ("no", "ground") and o.get("reasons"):
                o["reasons"].insert(0, f"Cannot reach a {round((1 - cap) * 100):g}% safety reserve within the size limits "
                                       "(the checks listed are over the reserved share of their limits)")
    order = {"safe": 0, "tank": 1, "improve": 2, "ground": 3, "inputs": 4, "no": 5}
    buildable = ("safe", "tank", "improve")
    # among the options that can be built, the cheapest fully priced one comes first, whatever its status;
    # an option with unpriced items (no rate given) cannot be compared fairly and goes after them
    options.sort(key=lambda o: (0 if o["status"] in buildable else 1,
                                1 if o.get("unpriced") else 0,
                                o.get("cost") if o.get("cost") is not None else 1e30, order[o["status"]]))
    from .costing import explain_option
    priced = [o["cost"] for o in options if o["status"] in buildable and o.get("cost") is not None
              and not o.get("unpriced")]
    for o in options:
        o["what_happens"] = explain_option(o, min(priced) if priced else None)
    safe = [o for o in options if o["status"] == "safe"]
    first = options[0] if options and options[0]["status"] in buildable and options[0].get("objective") == "cost" \
        and options[0].get("cost") is not None and not options[0].get("unpriced") else None
    if first and first["status"] != "safe":
        word = {"tank": "with anchor bolts or a shear key holding the empty tank against sliding",
                "improve": "on improved ground"}[first["status"]]
        rec = (f"Lowest cost: {first['label']} {word}, ₹{first['cost']:,.0f} with the rates given. "
               + (f"The cheapest option that needs nothing extra is {safe[0]['label']}"
                  + (f" at ₹{safe[0]['cost']:,.0f}." if safe[0].get("cost") is not None else ".") if safe else ""))
    elif safe:
        b = safe[0]
        rec = (f"{b['label']} is the {'cheapest' if b.get('objective') == 'cost' else 'leanest'} safe option"
               + (f" ({len(safe) - 1} other safe option{'s' if len(safe) > 2 else ''} below)." if len(safe) > 1 else "."))
    elif any(o["status"] == "tank" for o in options):
        b = next(o for o in options if o["status"] == "tank")
        rec = (f"{b['label']} works for every foundation check. Friction alone does not hold the empty tank against "
               "sliding: design the anchor bolts for shear or add a shear key, or use the vendor's empty weight.")
    elif any(o["status"] == "improve" for o in options):
        b = next(o for o in options if o["status"] == "improve")
        im = b["improvement"]
        nf = im.get("settlement_factor") or 1
        if im["sbc_net"] > (im.get("sbc_now") or 0) + 1e-6:
            rec = (f"Keep the {b['label']}: it works once the ground under the tank is improved to a net SBC of "
                   f"{im['sbc_net']:.0f} kPa" + (f" and a settlement improvement factor of {nf:g}" if nf > 1 else "")
                   + ". The present soil cannot carry the tank itself, whatever the foundation size.")
        else:
            rec = (f"Use the {b['label']}. The soil carries the load, but it settles slightly too much: improve it by a "
                   f"settlement factor of {nf:g} (see the ground improvement steps).")
    elif any(o["status"] == "ground" for o in options):
        rec = ("No option is safe on the present ground: bearing capacity or settlement fails. Improve the ground "
               "and re-enter the improved soil values, or enter pile data so the piled options can carry the load.")
    else:
        rec = "No option is safe yet. See the reasons under each method."
    if not safe and not any(o["status"] in ("tank", "improve") for o in options):
        sized = [o for o in options if o.get("counts")]
        if sized:
            c = min(sized, key=lambda o: o["counts"]["FAIL"])
            rec += (f" Closest: {c['label']} ({c['counts']['FAIL']} check{'s' if c['counts']['FAIL'] != 1 else ''} "
                    f"still failing after sizing).")
    return {"ready": True, "top_above_fgl": top, "options": options, "recommendation": rec,
            "objective": objective, "seconds": round(time.time() - t0, 1),
            "note": "Safe = every check passes on the numbers with the values given."}
