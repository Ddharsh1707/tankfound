"""Ringwall foundation calculation laid out section by section like a contractor's design calculation
(A.1 basic data ... A.9 settlement, bearing capacity), with the formulas done correctly.

Every number comes from the engine: derivation lines are the engine's own CalcSteps and every PASS / FAIL is a
CheckResult from ``run_checks``. Nothing here sets a status. When the design is a reference design that was issued
with its own calculation, ``comparison`` lists the issued value of each line beside the value calculated here, and
says why they differ.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Optional

from ..core import clauses as C
from ..core.result import CalcStep, CheckResult
from . import run as R
from .run import Acc, DesignInput, Missing

_ERR = (Missing, ValueError, ArithmeticError, TypeError, KeyError)


def _ref(s_clause) -> str:
    if s_clause is None:
        return ""
    return f"{s_clause.standard} {s_clause.reference}".strip()


def _line(s: CalcStep, key: str = "") -> dict[str, Any]:
    return {"key": key, "item": s.name, "symbol": s.symbol, "formula": s.formula, "sub": s.substitution,
            "value": s.value, "unit": s.unit, "ref": _ref(s.clause), "note": s.note}


def _data(key: str, item: str, value: Any, unit: str, note: str = "", symbol: str = "") -> dict[str, Any]:
    return {"key": key, "item": item, "symbol": symbol, "formula": "input", "sub": "", "value": value, "unit": unit,
            "ref": "", "note": note}


def _check(c: CheckResult) -> dict[str, Any]:
    return {"id": c.check_id, "name": c.name, "status": c.status.value, "demand": c.demand, "capacity": c.capacity,
            "comparator": c.comparator, "unit": c.unit, "case": c.load_case, "ref": _ref(c.clause),
            "missing": list(c.missing_inputs), "actions": list(c.corrective_actions),
            "steps": [_line(s) for s in c.steps]}


# ------------------------------------------------------------------ reference: the issued calculation, rev 00
# Values as printed in the issued calculation of the reference tank, with the reason each one differs. Used only
# when the design carries meta.reference == "issued-rev00".
ISSUED_REV00: list[dict[str, Any]] = [
    {"key": "Wr", "item": "Roof weight incl. stiffeners", "page": "3", "issued": 296.0, "unit": "kN",
     "why": "stiffener weight left out of the roof total (17.7 kg/m x 13.98 m x 40 = 97.1 kN)"},
    {"key": "Ws", "item": "Shell weight", "page": "4", "issued": 1488.29, "unit": "kN",
     "why": "top course (0.5 m x 24 mm) left out of the total"},
    {"key": "Xs", "item": "Shell centre of gravity above base", "page": "4", "issued": 15.93, "unit": "m",
     "why": "course heights measured from the top of the shell, top course left out"},
    {"key": "Wp", "item": "Product weight", "page": "4", "issued": 105121.15, "unit": "kN", "why": ""},
    {"key": "Wi", "item": "Impulsive weight", "page": "4", "issued": 69713.82, "unit": "kN", "why": ""},
    {"key": "Wc", "item": "Convective weight", "page": "4", "issued": 35727.1, "unit": "kN", "why": ""},
    {"key": "Xi", "item": "Height of impulsive force", "page": "4", "issued": 6.75, "unit": "m", "why": ""},
    {"key": "Xc", "item": "Height of convective force", "page": "4", "issued": 5.18, "unit": "m",
     "why": "arithmetic error in E.6.1.2.1-3"},
    {"key": "Ti", "item": "Impulsive period", "page": "5", "issued": 0.0372, "unit": "s",
     "why": "bottom plate (6 mm) used for the shell thickness and units mixed"},
    {"key": "Tc", "item": "Convective period", "page": "5", "issued": 5.43, "unit": "s", "why": ""},
    {"key": "Ai", "item": "Impulsive coefficient Ai", "page": "5", "issued": 0.2537, "unit": "-",
     "why": "issued uses the full zone factor Z (MCE) and Rwi 3.5; design level is Z/2 (IS 1893-1 6.4.2) and an "
            "anchored tank takes Rwi 4.0"},
    {"key": "Ac", "item": "Convective coefficient Ac", "page": "5", "issued": 0.063, "unit": "-",
     "why": "importance factor dropped from the expression; and Z vs Z/2 as for Ai"},
    {"key": "Mrw", "item": "Ringwall seismic moment", "page": "5", "issued": 127443.0, "unit": "kNm",
     "why": "follows Ai, Xs, Xc and the roof weight"},
    {"key": "V", "item": "Seismic base shear", "page": "6", "issued": 18177.47, "unit": "kN",
     "why": "bottom plate Wf left out and Ac x Wc x Xc used for Ac x Wc; and Z vs Z/2"},
    {"key": "J", "item": "Anchorage ratio J", "page": "6", "issued": 8.57, "unit": "-",
     "why": "wa taken as 1.96 HL D Ge (not in API 650), Ge 1.215 for 0.99, wint from liquid head"},
    {"key": "Vs", "item": "Seismic sliding resistance", "page": "6", "issued": 41757.28, "unit": "kN", "why": ""},
    {"key": "Fw", "item": "Wind base shear adopted", "page": "8", "issued": 1190.0, "unit": "kN", "why": ""},
    {"key": "Mw", "item": "Wind moment adopted", "page": "8", "issued": 14848.64, "unit": "kNm", "why": ""},
    {"key": "q_op", "item": "Ringwall bearing, operating", "page": "9", "issued": 76.46, "unit": "kPa",
     "why": "liquid taken over t/2 only, not over the inner footing projection; wall below FGL left out of W2"},
    {"key": "q_seis", "item": "Ringwall bearing, seismic", "page": "9", "issued": 140.72, "unit": "kPa",
     "why": "vendor line load 93.3 kN/m used instead of the line load from Mrw; liquid over t/2 only"},
    {"key": "q_wind", "item": "Ringwall bearing, wind", "page": "9", "issued": 93.09, "unit": "kPa",
     "why": "wind shear per metre divided by Z as if it were a moment"},
    {"key": "As_ftg", "item": "Footing bottom steel provided", "page": "10", "issued": 1357.2, "unit": "mm2/m",
     "why": "T12 @ 150 is 754 mm2/m (1000/150 bars per metre, not 12)"},
    {"key": "Ast_ftg", "item": "Footing bottom steel required", "page": "10", "issued": 1173.2, "unit": "mm2/m",
     "why": "moment taken as p L instead of p L^2 / 2"},
    {"key": "tau_v", "item": "Footing shear stress", "page": "10", "issued": 0.42, "unit": "MPa",
     "why": "shear taken at the wall face instead of at d; the issued sheet also called 0.42 > 0.29 safe"},
    {"key": "As_hoop", "item": "Hoop steel required", "page": "11", "issued": 15999.15, "unit": "mm2",
     "why": "load factor 1.5 and PIP factor 1.6 both applied"},
    {"key": "sigma_ct", "item": "Ringwall concrete direct tension", "page": "12", "issued": 2.27, "unit": "MPa",
     "why": "compared with 0.7 sqrt(fck) = 4.14 (flexural strength); IS 3370 direct tension limit applies"},
    {"key": "q_pad", "item": "Tank pad pressure, operating", "page": "14", "issued": 197.52, "unit": "kPa",
     "why": "90,420 kN used instead of the operating weight; compared with 288.75 at 4.5 m depth"},
    {"key": "S_centre", "item": "Total settlement, centre", "page": "15", "issued": 38.86, "unit": "mm",
     "why": "tank load spread as if on the 2.25 m footing; WMM taken as the compressible layer"},
    {"key": "S_edge", "item": "Total settlement, edge", "page": "15", "issued": 26.46, "unit": "mm",
     "why": "as for the centre"},
    {"key": "S_diff", "item": "Differential settlement", "page": "15", "issued": 12.4, "unit": "mm",
     "why": "as for the centre"},
    {"key": "uplift_ratio", "item": "Global uplift: foundation weight / uplift", "page": "13", "issued": 1.24,
     "unit": "-", "why": "dry weights; the issued pages put the water table at ground level, so buoyant weight applies"},
]


# Lines of the issued calculation that can be checked with a calculator from its own numbers. "expr" is evaluated
# here, so every "calculator gives" value is computed, not typed in.
ARITH_REV00: list[dict[str, Any]] = [
    {"page": "10", "item": "Footing steel T12 @ 150", "says": "1357.2 mm2/m", "shown": "113.1 x 1000 / 150",
     "expr": "113.1 * 1000 / 150", "unit": "mm2/m",
     "note": "1000 / 150 = 6.67 bars per metre, not 12"},
    {"page": "10", "item": "Footing shear", "says": "tau_v 0.42 vs tau_c 0.29: Safe", "shown": "0.42 > 0.29",
     "expr": "0.42 > 0.29", "result": "0.42 is larger than 0.29: the check fails", "unit": "",
     "note": "tau_v exceeds tau_c, so on its own numbers this check fails; \"Safe\" is wrong"},
    {"page": "10", "item": "Footing cantilever moment", "says": "140.72 x 0.825 = 116.09 kNm/m",
     "shown": "140.72 x 0.825^2 / 2", "expr": "140.72 * 0.825 ** 2 / 2", "unit": "kNm/m",
     "note": "a cantilever under uniform pressure carries p L^2 / 2"},
    {"page": "4", "item": "Shell weight, all 14 courses", "says": "1488.29 kN",
     "shown": "203.88 + 183.49 + 2 x 163.1 + 142.71 + 122.33 + 101.94 + 2 x 81.55 + 4 x 61.16 + 81.55",
     "expr": "203.88 + 183.49 + 2 * 163.1 + 142.71 + 122.33 + 101.94 + 2 * 81.55 + 4 * 61.16 + 81.55",
     "unit": "kN", "note": "the top course (81.55 kN) is left out of the total"},
    {"page": "12", "item": "Ringwall concrete tension", "says": "4499.76 x 1000 / (600 x 2200) = 2.27 N/mm2",
     "shown": "4499.76 x 1000 / (600 x 2200)", "expr": "4499.76 * 1000 / (600 * 2200)", "unit": "MPa",
     "note": "the expression as written; 2.27 comes from the unfactored tension"},
    {"page": "14", "item": "Allowable for the tank pad", "says": "288.75 kN/m2", "shown": "(150 + 18 x 4.5) x 1.25",
     "expr": "(150 + 18 * 4.5) * 1.25", "unit": "kPa",
     "note": "capacity 4.5 m down plus the 25% wind / seismic increase, used for the static case. At founding "
             "level the static gross allowable is 150 + 18 x 1.0 = 168 kPa"},
    {"page": "5", "item": "Convective height Xc", "says": "5.18 m",
     "shown": "[1 - (cosh(2.447) - 1) / (2.447 sinh(2.447))] x 18",
     "expr": "(1 - (math.cosh(3.67*18/27) - 1) / ((3.67*18/27) * math.sinh(3.67*18/27))) * 18", "unit": "m",
     "note": "API 650 E.6.1.2.1-3 with 3.67 H/D = 2.447"},
    {"page": "6", "item": "Effective specific gravity Ge", "says": "1.215", "shown": "1.02 x (1 - 0.4 x 0.07)",
     "expr": "1.02 * (1 - 0.4 * 0.07)", "unit": "-", "note": "G (1 - 0.4 Av), API 650 E.6.1.4"},
]

# What the issued calculation said for each check the app fails, for the reference design
ISSUED_SAID: dict[str, str] = {
    "BRG-PAD-OPERATING": "197.5 kPa vs 288.75 \"Safe\" (90,420 kN used, allowable taken at 4.5 m depth x 1.25)",
    "BRG-PAD-HYDROTEST": "205.7 kPa vs 288.75 \"Safe\" (allowable taken at 4.5 m depth x 1.25)",
    "SET-CENTRE": "38.86 mm \"Safe\" (tank load spread as if on the 2.25 m footing)",
    "SET-EDGE": "26.46 mm \"Safe\" (same method)",
    "SET-DIFF": "12.4 mm \"Safe\" (same method)",
    "WIND-SLIDE": "FOS 5.18 \"Safe\" (721 kN used for 1190 kN; foundation weight counted as holding the tank)",
    "ANCH-SHEAR": "bolts not designed (refers to the GA and the EIL standard)",
    "ANCH-INT": "bolts not designed",
    "RW-RING": "not checked (the ringwall treated as a straight strip)",
    "RW-TENSION": "2.27 vs 4.14 N/mm2 \"Safe\" (4.14 = 0.7 sqrt(fck) is the flexural strength, not a tension limit)",
    "UPL-GLOBAL": "ratio 1.24 (dry weights; page 16 puts the water table at ground level)",
}


def why_fail(inp: DesignInput, checks: dict[str, CheckResult], reference: bool) -> list[dict[str, Any]]:
    """The failing checks grouped by cause, each cause worked out from the design itself.
    kind: "real" (fails with these inputs under the code method), "input" (turns on an input that should be
    confirmed), "default" (turns on a stricter method option the engineer may change). Changes no status."""
    a = Acc(inp, [])
    fail = {k: c for k, c in checks.items() if c.status.value == "FAIL"}
    out: list[dict[str, Any]] = []
    done: set[str] = set()

    def add(ids, title, kind, text, action=None, action_label=""):
        ids = [i for i in ids if i in fail]
        if not ids:
            return
        done.update(ids)
        out.append({"ids": ids, "title": title, "kind": kind, "text": text, "action": action,
                    "action_label": action_label,
                    "checks": [{"id": i, "name": fail[i].name, "demand": fail[i].demand,
                                "capacity": fail[i].capacity, "unit": fail[i].unit} for i in ids],
                    "issued": "; ".join(dict.fromkeys(ISSUED_SAID[i] for i in ids if i in ISSUED_SAID))
                    if reference else ""})

    def safe_add(fn):
        try:
            fn()
        except _ERR:
            pass

    def pad():
        c = fail.get("BRG-PAD-OPERATING") or fail.get("BRG-PAD-HYDROTEST")
        if c is None:
            return
        over = c.capacity - a.v("sbc_net")            # gamma Df added to the net SBC
        add(["BRG-PAD-OPERATING", "BRG-PAD-HYDROTEST"], "Tank pad bearing", "real",
            f"The full tank presses {c.demand:.1f} kPa on the ground; {c.capacity:.1f} kPa is allowed "
            f"({a.v('sbc_net'):g} net + {over:.0f} overburden). The ground under the whole tank, after improvement, "
            f"must give at least {c.demand - over:.0f} kPa net, proven by plate load tests (IS 1888).")

    def settle():
        ids = [k for k in ("SET-CENTRE", "SET-EDGE", "SET-DIFF") if k in fail]
        if not ids:
            return
        lay = inp.soil_layers.rows if inp.soil_layers else []
        es = [float(r.get("Es") or 0) for r in lay if r.get("Es")]
        st = R.settlement(a)
        vals = ", ".join(f"{checks[k].demand:.0f} / {checks[k].capacity:.0f}" for k in ("SET-CENTRE", "SET-EDGE",
                                                                                      "SET-DIFF") if k in checks)
        txt = (f"Centre, edge and centre-to-edge settlement are {vals} mm (value / limit). They follow from the soil "
               f"stiffness in the soil table, Es = {', '.join(f'{e / 1000:g}' for e in es) or '?'} MPa.")
        if (st.get("cons_c") or 0.0) < 1e-6 and es:
            worst = max(checks[k].demand / checks[k].capacity for k in ("SET-CENTRE", "SET-EDGE", "SET-DIFF")
                        if k in checks and checks[k].capacity)
            txt += (f" With no clay layer this is elastic settlement, which scales with 1/Es: all three limits pass "
                    f"at about {min(es) * worst / 1000:.0f} MPa.")
        add(ids, "Settlement", "input", txt + " Confirm Es (and any clay Cc, e0) by depth from the soil report.")

    def wind():
        V = R.wind_action(a, "shear").value
        N = R.shell_roof_kN(a) + R.Wf(a) - a.v("design_pressure") * math.pi * a.v("D") ** 2 / 4.0
        F = a.v("mu") * N / a.v("fs_wind_sliding")
        txt = (f"Friction under the empty tank holds {a.v('mu'):g} x {N:.0f} / {a.v('fs_wind_sliding'):g} = {F:.0f} kN, "
               f"less than the wind shear {V:.0f} kN, so the bolts must take the shear, and the concrete edge in "
               "front of each bolt is too weak for it.")
        isw = _safe(lambda: R.wind_calc(a)[3].value)
        if isw:
            txt += f" IS 875-3 gives {isw:.0f} kN against the vendor's {V:.0f} kN: confirm the vendor value."
        add(["WIND-SLIDE", "ANCH-SHEAR", "ANCH-INT"], "Wind sliding and bolt shear", "input",
            txt + " Fixes: anchor (hairpin) reinforcement round the bolts, or shear lugs.")

    def tension():
        c = fail.get("RW-TENSION")
        if c is None:
            return
        basis = str(inp.values["rw_tension_basis"].value) if "rw_tension_basis" in inp.values else ""
        if basis.startswith("uncracked"):
            add(["RW-TENSION"], "Concrete hoop tension", "default",
                f"Uncracked concrete tension {c.demand:.2f} MPa against the IS 3370 limit {c.capacity:.1f} MPa. IS 3370 "
                "is written for walls that hold liquid; this ringwall holds soil. If the engineer does not need the "
                "ringwall uncracked, the cracked basis applies: the hoop steel carries all the tension.",
                {"rw_tension_basis": "cracked (steel only)"}, "Check with the cracked basis")
        else:
            add(["RW-TENSION"], "Concrete hoop tension", "real", f"{c.demand:.2f} against {c.capacity:.2f} MPa.")

    def uplift():
        if "UPL-GLOBAL" not in fail:
            return
        rw = R.ringwall(a)
        wet, dry = R.ring_total(a, rw, buoyant=True), R.ring_total(a, rw)
        U, gw, fs = a.v("uplift_mds"), a.v("gwt_depth"), a.v("fs_uplift")
        deep = a.v("Df") + 0.5
        add(["UPL-GLOBAL"], "Global uplift", "input",
            f"With the water table {gw:g} m below ground the foundation weighs {wet:.0f} kN (buoyant) against "
            f"{U:.0f} kN uplift x {fs:g}; dry it weighs {dry:.0f} kN (ratio {dry / U:.2f}). Confirm the design water "
            "table from the soil report.",
            {"gwt_depth": round(deep, 2)} if gw < deep else None,
            f"Check with the water table {deep:g} m down" if gw < deep else "")

    def ring():
        c = fail.get("RW-RING")
        if c is None:
            return
        add(["RW-RING"], "Ring bending steel", "real",
            f"The footing carries the shell load off-centre; a closed ring resists that by bending round its "
            f"circumference, which needs {c.demand:.0f} mm2 of circumferential steel; {c.capacity:.0f} mm2 is provided. "
            "Treating the ringwall as a straight strip instead (the other method option) avoids ring bending but "
            "loads the soil under the footing unevenly, which is worse here. The exact bars that pass are on the "
            "check's card.")

    for fn in (pad, ring, settle, wind, tension, uplift):
        safe_add(fn)
    for cid, c in fail.items():                       # anything else: its own fixes
        if cid not in done:
            add([cid], c.name, "real", "; ".join(c.corrective_actions) or "See the fixes on this check.")
    order = {"real": 0, "input": 1, "default": 2}
    return sorted(out, key=lambda x: order[x["kind"]])


def _from_check(checks: dict[str, CheckResult], cid: str, key: str, side: str, byk: dict) -> None:
    """The step of a check whose value is the check's demand (or capacity), as the formula line for ``key``."""
    c = checks.get(cid)
    if c is None or getattr(c, side) is None:
        return
    target = float(getattr(c, side))
    for st in reversed(c.steps):
        if abs(float(st.value) - target) <= 1e-6 * max(1.0, abs(target)):
            byk[key] = _line(st, key)
            return


def _safe(fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except _ERR:
        return None


def build(inp: DesignInput) -> dict[str, Any]:
    if inp.meta.method not in ("ringwall_strip",):
        raise ValueError("The calculation in this format is made for a ringwall with footing (ringwall_strip).")
    inp = R.with_derived(inp)
    errors = R.validate_inputs(inp)
    checks = {c.check_id: c for c in R.run_checks(inp)}
    a = Acc(inp, errors)
    vals: dict[str, float] = {}                     # key -> value of the line, for the comparison
    byk: dict[str, dict] = {}
    sections: list[dict[str, Any]] = []

    def sec(no: str, title: str, lines: list, ids: tuple[str, ...] = (), note: str = "") -> None:
        cs = [_check(checks[i]) for i in ids if i in checks]
        sections.append({"no": no, "title": title, "lines": [x for x in lines if x], "checks": cs, "note": note})
        for x in lines:
            if x and x.get("key") and isinstance(x.get("value"), (int, float)):
                vals[x["key"]] = float(x["value"])
                byk[x["key"]] = x

    def fv(k):
        f = inp.values.get(k)
        return None if f is None or f.value in (None, "") else f.value

    # A.1 basic data
    data = []
    for k, item, unit in (("D", "Tank inner diameter", "m"), ("H_shell", "Shell height", "m"),
                          ("HL", "Design liquid height", "m"), ("rho", "Liquid density", "kg/m3"),
                          ("design_pressure", "Design internal pressure", "kPa"),
                          ("empty_t", "Empty weight (vendor)", "t"), ("operating_t", "Operating weight (vendor)", "t"),
                          ("hydrotest_t", "Hydrotest weight (vendor)", "t"),
                          ("wind_shear", "Wind shear (vendor)", "kN"), ("wind_moment", "Wind moment (vendor)", "kNm"),
                          ("seismic_moment_vendor", "Seismic moment (vendor)", "kNm"),
                          ("uplift_mds", "Design uplift (vendor / tender)", "kN"),
                          ("wall_t", "Ringwall thickness", "m"), ("wall_h", "Ringwall height above footing", "m"),
                          ("footing_b", "Footing width", "m"), ("footing_D", "Footing thickness", "m"),
                          ("inner_proj", "Footing inner projection", "m"), ("Df", "Founding depth below FGL", "m"),
                          ("bolt_circle", "Anchor bolt circle", "m"), ("n_anchors", "Number of anchor bolts", "nos"),
                          ("anchor_dia", "Anchor bolt diameter", "mm"), ("fck", "Concrete grade fck", "MPa"),
                          ("fy", "Steel fy", "MPa"), ("cover", "Clear cover", "mm"),
                          ("sbc_net", "Net safe bearing capacity", "kPa"), ("mu", "Base friction coefficient", "-"),
                          ("gamma_soil", "Soil unit weight", "kN/m3"), ("gamma_c", "Concrete unit weight", "kN/m3"),
                          ("steel_gamma", "Steel unit weight", "kN/m3"), ("gwt_depth", "Water table below FGL", "m")):
        v = fv(k)
        if v is not None:
            f = inp.values[k]
            data.append(_data(k, item, v, unit, f.source))
    gl = _safe(lambda: CalcStep("Liquid unit weight", "gamma_L", "rho g / 1000", f"{a.v('rho')} x 9.81 / 1000",
                                R.gammaL(a), "kN/m3", C.STATICS))
    data.append(_line(gl, "gamma_L") if gl else None)
    sec("A.1", "Tank and basic data", data)

    # A.1.2 weights
    lines = []
    sh = _safe(lambda: R.shell(a))
    if fv("roof_weight") is not None:
        lines.append(_data("Wr", "Roof weight incl. structure, Wr", float(fv("roof_weight")), "kN",
                           inp.values["roof_weight"].source, "Wr"))
        lines.append(_data("Xr", "Roof centre of gravity above shell base, Xr", float(fv("roof_cg")) if fv("roof_cg")
                           is not None else None, "m", inp.values["roof_cg"].source if fv("roof_cg") is not None else "",
                           "Xr"))
    if sh:
        for c in sh.courses:
            lines.append({"key": "", "item": f"Course {c.number}: {c.height_m:g} m x {c.thickness_mm:g} mm",
                          "symbol": f"W{c.number}", "formula": "pi D h t gamma_s; y = course bottom + h/2",
                          "sub": f"y = {c.bottom_elev_m:.2f} + {c.height_m / 2:.2f} = {c.cg_elev_m:.2f} m above base",
                          "value": c.weight_kN, "unit": "kN", "ref": "", "note": ""})
        lines.append(_line(sh.steps[0], "Ws"))
        lines.append(_line(sh.steps[1], "Xs"))
    wf = _safe(lambda: R.wts.bottom_plate_weight(a.v("bottom_plate_dia"), a.v("bottom_plate_t"), a.v("steel_gamma")))
    lines.append(_line(wf, "Wf") if wf else None)
    srm = _safe(lambda: R.shell_roof_kN(a) / (math.pi * a.v("D")))
    if srm is not None:
        lines.append({"key": "w_shell", "item": "Shell + roof load per metre on the ringwall", "symbol": "w",
                      "formula": "(Ws + Wr) / (pi D)", "sub": f"{R.shell_roof_kN(a):.1f} / (pi x {a.v('D')})",
                      "value": srm, "unit": "kN/m", "ref": "", "note": "bottom plate bears on the tank pad"})
    sec("A.1.2", "Load calculation: roof, shell, bottom plate", lines)

    # A.2 seismic
    lines = []
    wp = _safe(lambda: R.wts.product_weight(a.v("D"), a.v("HL"), R.gammaL(a)))
    lines.append(_line(wp, "Wp") if wp else None)
    ms = _safe(lambda: R.masses(a))
    if ms:
        for s, k in zip(ms.steps, ("Wi", "Wc", "Xi", "Xc")):
            lines.append(_line(s, k))
    ti = _safe(lambda: R.sei.impulsive_period(a.v("Ci"), a.v("HL"), a.v("D"),
                                              float(a.table("shell_courses")[0]["thickness_mm"]), a.v("rho"),
                                              a.v("E_steel")))
    lines.append(_line(ti, "Ti") if ti else None)
    tc = _safe(lambda: R.sei.convective_period(a.v("D"), a.v("HL")))
    lines.append(_line(tc, "Tc") if tc else None)
    for k, item in (("Ai", "Impulsive spectral acceleration Ai"), ("Ac", "Convective spectral acceleration Ac"),
                    ("Av", "Vertical acceleration Av")):
        if fv(k) is not None:
            lines.append(_data(k, item, float(fv(k)), "-", inp.values[k].source, k))
    m = _safe(lambda: R.Mrw(a))
    lines.append(_line(m, "Mrw") if m else None)
    if m and fv("seismic_moment_vendor") is not None:
        lines.append({"key": "", "item": "Vendor seismic moment, for comparison", "symbol": "M_vendor",
                      "formula": "vendor data", "sub": "", "value": float(fv("seismic_moment_vendor")), "unit": "kNm",
                      "ref": "", "note": "the checks use Mrw computed above"})
    v = _safe(lambda: R.base_shear(a))
    lines.append(_line(v, "V") if v else None)
    j = _safe(lambda: R.J(a))
    if j:
        for s in j.steps:
            lines.append(_line(s, "J" if s.symbol == "J" else ""))
    vs = _safe(lambda: R.sei.sliding_resistance(a.v("mu"), R.shell(a).total_weight_kN, a.v("roof_weight"), R.Wf(a),
                                                R.Wp(a), a.v("Av")))
    lines.append(_line(vs, "Vs") if vs else None)
    if vs and v:
        lines.append({"key": "FS_slide", "item": "Factor of safety against seismic sliding", "symbol": "FS",
                      "formula": "Vs / V", "sub": f"{vs.value:.0f} / {v.value:.0f}", "value": vs.value / v.value,
                      "unit": "-", "ref": "API 650 E.7.6", "note": ""})
    ve = _safe(lambda: a.v("Ai") * (R.shell(a).total_weight_kN + a.v("roof_weight") + R.Wf(a)))
    if ve is not None:
        vse = a.v("mu") * (R.shell(a).total_weight_kN + a.v("roof_weight") + R.Wf(a)) * (1 - 0.4 * a.v("Av"))
        lines.append({"key": "V_empty", "item": "Base shear, tank empty", "symbol": "V_e", "formula": "Ai (Ws + Wr + Wf)",
                      "sub": "", "value": ve, "unit": "kN", "ref": "API 650 E.6.1", "note": "liquid terms are zero"})
        lines.append({"key": "Vs_empty", "item": "Sliding resistance, tank empty", "symbol": "Vs_e",
                      "formula": "mu (Ws + Wr + Wf)(1 - 0.4 Av)", "sub": "", "value": vse, "unit": "kN",
                      "ref": "API 650 E.7.6", "note": f"factor of safety {vse / ve:.2f}" if ve else ""})
    sec("A.2", "Seismic: masses, periods, moment, base shear, anchorage ratio, sliding (API 650 Annex E)", lines,
        ("SEIS-SLIDE",))

    # A.3 wind
    lines = []
    wc = _safe(lambda: R.wind_calc(a))
    if wc:
        for s, k in zip(wc, ("Vz", "pz", "pd", "F_is875", "M_is875")):
            lines.append(_line(s, k))
    fw = _safe(lambda: R.wind_action(a, "shear"))
    mw = _safe(lambda: R.wind_action(a, "moment"))
    lines.append(_line(fw, "Fw") if fw else None)
    lines.append(_line(mw, "Mw") if mw else None)
    if mw:
        res = _safe(lambda: R.shell_roof_kN(a) * a.v("D") / 2.0)
        if res is not None:
            lines.append({"key": "wind_ot", "item": "Wind overturning: shell + roof weight x D/2 over Mw",
                          "symbol": "ratio", "formula": "(Ws + Wr) D/2 / Mw",
                          "sub": f"{res:.0f} / {mw.value:.0f}", "value": res / mw.value if mw.value else 0.0,
                          "unit": "-", "ref": "",
                          "note": "anchored tank: the bolts carry the overturning (see anchor checks)"})
    sec("A.3", "Wind: IS 875-3 and vendor values, sliding with tank empty", lines, ("WIND-SLIDE",))

    # A.4 line loads
    lines = []
    if m:
        from ..modules.ringwall_loads import moment_line_load
        lines.append(_line(moment_line_load(m.value, a.v("D"), "Mrw"), "w_E"))
    if mw:
        lines.append(_line(CalcStep("Wind line load on the ringwall", "w_W", "1.273 Mw / D^2",
                                    f"1.273 x {mw.value:.0f} / {a.v('D')}^2", 1.273 * mw.value / a.v("D") ** 2,
                                    "kN/m", C.STATICS), "w_W"))
    sec("A.4", "Line loads on the ringwall from overturning moments", lines,
        note="Peak line load of a moment M on a ring of diameter D: 4M / (pi D^2) = 1.273 M / D^2.")

    # A.5 ringwall bearing
    lines = []
    for case, key in (("operating", "q_op"), ("hydrotest", "q_hydro"), ("seismic", "q_seis")):
        r = _safe(lambda case=case: R.strip_pressure(a, case))
        if r:
            lines.append({"key": key, "item": f"Ringwall footing pressure, {case}", "symbol": "q",
                          "formula": "P / b (ring action)" if R.ring_action(a) else "P/b (1 + 6e/b)",
                          "sub": r[3][0].substitution if r[3] else "", "value": r[0], "unit": "kPa", "ref": "",
                          "note": ""})
    wind_chk = None
    rop = _safe(lambda: R.strip_pressure(a, "operating"))
    if rop and mw:
        ww = 1.273 * mw.value / a.v("D") ** 2
        b = R.ringwall(a)["b"]
        qw = (rop[2] + ww) / b if R.ring_action(a) else None
        if qw is not None:
            inc = a.v("seismic_bearing_increase")
            allow = R.brg.gross_allowable(a.v("sbc_net"), a.v("gamma_soil"), a.v("Df"), inc,
                                          "same increase as for seismic").value_kPa
            lines.append({"key": "q_wind", "item": "Ringwall footing pressure, operating + wind", "symbol": "q",
                          "formula": "(P_operating + 1.273 Mw / D^2) / b",
                          "sub": f"({rop[2]:.1f} + {ww:.1f}) / {b}", "value": qw, "unit": "kPa", "ref": "",
                          "note": f"allowable {allow:.1f} kPa gross (increase {inc} as for seismic)"})
            wind_chk = CheckResult("BRG-RW-WIND", "Ringwall footing bearing, wind", qw, allow, "<=", "kPa",
                                   C.IS6403_BC, "Wind",
                                   steps=[CalcStep("Pressure with wind", "q", "(P + 1.273 Mw / D^2) / b",
                                                   f"({rop[2]:.1f} + {ww:.1f}) / {b}", qw, "kPa", C.STATICS)])
    sec("A.5", "Ringwall footing: soil pressure (operating, hydrotest, seismic, wind)", lines,
        ("BRG-RW-OPERATING", "BRG-RW-HYDROTEST", "BRG-RW-SEISMIC"),
        note="Loads per metre on the footing: shell + roof, liquid over the wall half-width plus the inner "
             "projection, ringwall, footing, fill inside the ring up to the tank bottom, soil over the outer "
             "projection.")
    if wind_chk is not None:
        sections[-1]["checks"].append(_check(wind_chk))
        vals["q_wind"] = wind_chk.demand

    # A.5.3 footing
    lines = []
    for cid, key_req, key_prov in (("FTG-FLEX", "Ast_ftg", "As_ftg"),):
        c = checks.get(cid)
        if c and c.demand is not None:
            vals[key_req], vals[key_prov] = c.demand, c.capacity
    c = checks.get("FTG-SHEAR")
    if c and c.demand is not None:
        vals["tau_v"] = c.demand
    _from_check(checks, "FTG-FLEX", "Ast_ftg", "demand", byk)
    _from_check(checks, "FTG-FLEX", "As_ftg", "capacity", byk)
    _from_check(checks, "FTG-SHEAR", "tau_v", "demand", byk)
    sec("A.5.3", "Footing slab: bending (M = p L^2 / 2) and one-way shear at d from the wall", lines,
        ("FTG-FLEX", "FTG-SHEAR"))

    # A.6 / A.7 ringwall
    c = checks.get("RW-HOOP")
    if c and c.demand is not None:
        vals["As_hoop"] = c.demand
    c = checks.get("RW-TENSION")
    if c and c.demand is not None:
        vals["sigma_ct"] = c.demand
    _from_check(checks, "RW-HOOP", "As_hoop", "demand", byk)
    _from_check(checks, "RW-TENSION", "sigma_ct", "demand", byk)
    sec("A.6", "Ringwall: hoop tension, hoop steel, concrete direct tension (IS 3370)", [],
        ("RW-HOOP", "RW-TENSION"))
    sec("A.7", "Ringwall: vertical steel and ring bending from the eccentric strip loads", [], ("RW-VERT", "RW-RING"))
    sec("A.7.1", "Anchor bolts: tension, concrete breakout, pull-out, shear (API 650 E.6.2, ACI 318 Ch. 17)", [],
        ("ANCH-J", "ANCH-SEISMIC", "ANCH-WIND", "ANCH-CONC", "ANCH-PULL", "ANCH-SHEAR", "ANCH-INT"))

    # A.8 uplift
    lines = []
    up = _safe(lambda: a.v("design_pressure") * math.pi * a.v("D") ** 2 / 4.0)
    if up is not None:
        lines.append({"key": "U_press", "item": "Uplift on the roof and bottom from internal pressure",
                      "symbol": "U_p", "formula": "p pi D^2 / 4",
                      "sub": f"{a.v('design_pressure')} x pi x {a.v('D')}^2 / 4", "value": up, "unit": "kN",
                      "ref": "API 650 F.4",
                      "note": f"resisted by shell + roof {R.shell_roof_kN(a):.0f} kN" if _safe(lambda: R.shell_roof_kN(a))
                      else ""})
    rw_ = _safe(lambda: R.ringwall(a))
    if rw_:
        dry = R.ring_total(a, rw_)
        wet = R.ring_total(a, rw_, buoyant=True)
        lines.append({"key": "W_fdn", "item": "Foundation weight (ringwall, footing, soil over it), dry",
                      "symbol": "W_dry", "formula": "sum of area x gamma x pi D_centroid", "sub": "", "value": dry,
                      "unit": "kN", "ref": "", "note": ""})
        lines.append({"key": "W_fdn_buoy", "item": "Foundation weight below the water table (buoyant)",
                      "symbol": "W_b", "formula": "as above, gamma - 9.81 below the water table", "sub": "",
                      "value": wet, "unit": "kN", "ref": "", "note": ""})
        U = fv("uplift_mds")
        if U:
            lines.append({"key": "uplift_ratio", "item": "Foundation weight / design uplift", "symbol": "W_b / U",
                          "formula": "W_b / U", "sub": f"{wet:.0f} / {float(U):.0f}", "value": wet / float(U),
                          "unit": "-", "ref": "", "note": "required factor in the UPL-GLOBAL check"})
    sec("A.8", "Buoyancy, global uplift and overturning", lines, ("UPL-GLOBAL", "OVT-ANCH"))

    # A.9 tank pad and settlement
    lines = []
    st = _safe(lambda: R.settlement(a))
    if st:
        lines += [
            {"key": "q_pad", "item": "Tank pad pressure, operating", "symbol": "q_pad", "formula": "W_op / (pi D^2 / 4)",
             "sub": "", "value": st["q_pad"], "unit": "kPa", "ref": "", "note": ""},
            {"key": "q_net", "item": "Net pressure on the soil", "symbol": "q_net", "formula": "q_pad - gamma Df_pad",
             "sub": "", "value": st["q_net"], "unit": "kPa", "ref": "", "note": ""},
            {"key": "Si_c", "item": "Immediate settlement, centre", "symbol": "Si,c",
             "formula": "elastic, loaded circle of diameter D", "sub": st["imm_method"], "value": st["imm_c"],
             "unit": "mm", "ref": "IS 8009-1", "note": ""},
            {"key": "Si_e", "item": "Immediate settlement, edge", "symbol": "Si,e", "formula": "same at r = D/2",
             "sub": "", "value": st["imm_e"], "unit": "mm", "ref": "IS 8009-1", "note": ""},
            {"key": "Sc_c", "item": "Consolidation settlement, centre", "symbol": "Sc,c",
             "formula": "sum Cc h / (1 + e0) log10((s0 + ds) / s0), Boussinesq stress under the circle", "sub": "",
             "value": st["cons_c"], "unit": "mm", "ref": "IS 8009-1", "note": ""},
            {"key": "Sc_e", "item": "Consolidation settlement, edge", "symbol": "Sc,e", "formula": "same at r = D/2",
             "sub": "", "value": st["cons_e"], "unit": "mm", "ref": "IS 8009-1", "note": ""},
            {"key": "S_centre", "item": "Total settlement, centre", "symbol": "S_c", "formula": "Si,c + Sc,c", "sub": "",
             "value": st["centre"], "unit": "mm", "ref": "", "note": ""},
            {"key": "S_edge", "item": "Total settlement, edge", "symbol": "S_e", "formula": "Si,e + Sc,e", "sub": "",
             "value": st["edge"], "unit": "mm", "ref": "", "note": ""},
            {"key": "S_diff", "item": "Centre-to-edge differential", "symbol": "dS", "formula": "S_c - S_e", "sub": "",
             "value": st["centre"] - st["edge"], "unit": "mm", "ref": "", "note": ""},
        ]
    sec("A.9", "Tank pad bearing and settlement", lines,
        ("BRG-PAD-OPERATING", "BRG-PAD-HYDROTEST", "SET-CENTRE", "SET-EDGE", "SET-DIFF"))

    # 9.4 bearing capacity of the ground
    lines = []
    imp = inp.meta.improvement or {}
    if fv("sbc_basis") is not None:
        lines.append(_data("sbc_basis", "Basis of the design SBC", fv("sbc_basis"), "",
                           inp.values["sbc_basis"].source))
    if imp.get("sbc_now") is not None:
        lines.append(_data("sbc_now", "Net SBC of the ground before improvement", imp["sbc_now"], "kPa"))
    if fv("improve_depth") is not None:
        lines.append(_data("improve_depth", "Treated ground thickness below founding level", fv("improve_depth"), "m",
                           inp.values["improve_depth"].source))
    if fv("improve_beyond") is not None:
        lines.append(_data("improve_beyond", "Treated ground extent beyond the footing edge", fv("improve_beyond"),
                           "m", inp.values["improve_beyond"].source))
    sec("9.4", "Bearing capacity of the ground and soil improvement (IS 6403, IS 1888)", lines,
        ("BRG-SBC-SUPPORT", "SITE-LIQ"))

    # comparison with an issued calculation, if this is the reference design
    comparison = []
    if (inp.meta.reference or "") == "issued-rev00":
        for row in ISSUED_REV00:
            ours = vals.get(row["key"])
            if ours is None:
                continue
            iss = row["issued"]
            same = abs(ours - iss) <= max(0.03 * abs(iss), 1e-9)
            ln = byk.get(row["key"], {})
            comparison.append({**row, "ours": ours, "same": same, "why": "" if same else row["why"],
                               "formula": ln.get("formula", ""), "sub": ln.get("sub", ""), "ref": ln.get("ref", "")})

    allc = [c for c in checks.values()] + ([wind_chk] if wind_chk else [])
    counts = {s: sum(1 for c in allc if c.status.value == s) for s in ("PASS", "FAIL", "NOT_CHECKED")}
    return {"tank_id": inp.meta.tank_id, "project": inp.meta.project_name, "revision": inp.meta.revision,
            "method": inp.meta.method, "sections": sections, "counts": counts,
            "failing": [{"id": c.check_id, "name": c.name, "demand": c.demand, "capacity": c.capacity,
                         "unit": c.unit} for c in allc if c.status.value == "FAIL"],
            "comparison": comparison,
            "arith": [{**{k: v for k, v in x.items() if k != "expr"},
                       "value": float(eval(x["expr"], {"math": math, "__builtins__": {}}))
                       if "result" not in x else None}
                      for x in ARITH_REV00] if (inp.meta.reference or "") == "issued-rev00" else [],
            "why": why_fail(inp, {**checks, **({wind_chk.check_id: wind_chk} if wind_chk else {})},
                            (inp.meta.reference or "") == "issued-rev00")}
