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
    {"key": "FS_slide", "item": "Seismic sliding FOS, tank full", "page": "6", "issued": 2.30, "unit": "-",
     "why": "follows the base shear: Ai with Z instead of Z/2"},
    {"key": "FS_slide_e", "item": "Seismic sliding FOS, tank empty", "page": "7", "issued": 1.85, "unit": "-",
     "why": "Ai with Z instead of Z/2"},
    {"key": "Fw", "item": "Wind base shear adopted", "page": "8", "issued": 1190.0, "unit": "kN", "why": ""},
    {"key": "Mw", "item": "Wind moment adopted", "page": "8", "issued": 14848.64, "unit": "kNm", "why": ""},
    {"key": "FS_wind_ot", "item": "Wind overturning FOS", "page": "8", "issued": 8.5, "unit": "-",
     "why": "the sheet's stabilising weight 9,347 kN is not broken down; here: corroded shell + roof and the "
            "foundation, buoyant below the water table"},
    {"key": "FS_wind_sl", "item": "Wind sliding FOS", "page": "8", "issued": 5.18, "unit": "-",
     "why": "divided by the IS 875 force 721 kN although 1,190 kN is the shear adopted; weights as for overturning"},
    {"key": "q_op", "item": "Ringwall footing pressure, DL + LL", "page": "9", "issued": 76.46, "unit": "kPa",
     "why": "wall height 1.7 m used for 2.2 m (1.7 above + 0.5 below ground); liquid e = 0.083 m where the inner "
            "half of the wall is 0.15 m from the footing centre. The soil below ground balances on both sides"},
    {"key": "q_seis", "item": "Ringwall footing pressure, DL + LL + EL", "page": "9", "issued": 140.72, "unit": "kPa",
     "why": "vendor line load 93.3 kN/m used instead of the line load from the moment (A.4); base-shear lever arm "
            "2.2 m instead of 2.7 m to the footing base; DL part as above"},
    {"key": "q_wind", "item": "Ringwall footing pressure, DL + LL + WL", "page": "9", "issued": 93.09, "unit": "kPa",
     "why": "wind shear per metre used as if it were the moment; no line load from the wind moment"},
    {"key": "As_ftg", "item": "Footing bottom steel provided", "page": "10", "issued": 1357.2, "unit": "mm2/m",
     "why": "T12 @ 150 is 754 mm2/m (1000/150 bars per metre, not 12)"},
    {"key": "Ast_ftg", "item": "Footing bottom steel required", "page": "10", "issued": 1173.2, "unit": "mm2/m",
     "why": "moment taken as q L instead of q L^2 / 2; the 0.12% minimum then governs"},
    {"key": "tau_v", "item": "Footing shear stress", "page": "10", "issued": 0.42, "unit": "MPa",
     "why": "shear taken at the wall face instead of at d; the issued sheet also called 0.42 > 0.29 safe"},
    {"key": "As_hoop", "item": "Hoop steel required (PIP)", "page": "11", "issued": 15999.15, "unit": "mm2",
     "why": "factored T (x 1.5) put into the PIP formula, whose 1.6 is already the load factor; water head used "
            "instead of the product head; F3 written as 0.01 for 8.76 kN/m"},
    {"key": "sigma_ct", "item": "Ringwall tensile stress", "page": "12", "issued": 2.27, "unit": "MPa",
     "why": "4499.76 x 1000 / (600 x 2200) is 3.41, not 2.27; here also the product head and F3 = 8.76 kN/m"},
    {"key": "uplift_ratio", "item": "Counterbalance ratio", "page": "13", "issued": 1.24, "unit": "-",
     "why": "dry weights although the sheet puts the water at ground level; the liquid over the inside of the wall "
            "(We) was worked out but not added"},
    {"key": "q_pad_h", "item": "Pressure under the tank, hydrotest", "page": "14", "issued": 205.7, "unit": "kPa",
     "why": "95,100 kN used; the vendor hydrotest weight is 11,739.8 t = 115,170 kN"},
    {"key": "q_pad", "item": "Pressure under the tank, operating", "page": "14", "issued": 197.52, "unit": "kPa",
     "why": "90,420 kN used; the vendor operating weight is 11,974 t = 117,465 kN, as the sheet itself uses in A.8.1"},
    {"key": "q_ring", "item": "Total pressure below the ringwall footing", "page": "14", "issued": 202.32,
     "unit": "kPa", "why": "operating load 90,420 kN as above"},
    {"key": "S_centre", "item": "Total settlement, centre", "page": "15", "issued": 38.86, "unit": "mm",
     "why": "the dry case was used although the sheet puts the water at ground level (its own wet case is 50.66 mm "
            "consolidation); the initial stress also leaves out the 1.0 m of soil above the footing level"},
    {"key": "S_edge", "item": "Total settlement, edge", "page": "15", "issued": 26.46, "unit": "mm",
     "why": "dry case used (the sheet's own wet case gives 3.32 + 35.69 = 39.0 mm); initial stress without the 1.0 m "
            "of soil above the footing level"},
    {"key": "S_diff", "item": "Differential settlement", "page": "15", "issued": 12.4, "unit": "mm",
     "why": "as for the centre and the edge"},
    {"key": "q_sbc", "item": "Bearing capacity achieved (settlement criterion)", "page": "20", "issued": 285.9,
     "unit": "kPa", "why": "8.40 + (38.5 - 8.40) x 3.5 / 4.61 = 31.25 t/m2, not 29.14"},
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
     "note": "gross capacity at the bottom of the WMM (4.5 m down) x 1.25; the sheet does not say where the 1.25 "
             "comes from. The app uses the sheet's method with these inputs; confirm the 1.25 with the soil report"},
    {"page": "5", "item": "Convective height Xc", "says": "5.18 m",
     "shown": "[1 - (cosh(2.447) - 1) / (2.447 sinh(2.447))] x 18",
     "expr": "(1 - (math.cosh(3.67*18/27) - 1) / ((3.67*18/27) * math.sinh(3.67*18/27))) * 18", "unit": "m",
     "note": "API 650 E.6.1.2.1-3 with 3.67 H/D = 2.447"},
    {"page": "6", "item": "Effective specific gravity Ge", "says": "1.215", "shown": "1.02 x (1 - 0.4 x 0.07)",
     "expr": "1.02 * (1 - 0.4 * 0.07)", "unit": "-", "note": "G (1 - 0.4 Av), API 650 E.6.1.4"},
]

# What the issued calculation said for each check the app fails, for the reference design
ISSUED_SAID: dict[str, str] = {
    "BRG-PAD-OPERATING": "197.5 kPa vs 288.75 \"Safe\" (90,420 kN used for 117,465 kN)",
    "BRG-PAD-HYDROTEST": "205.7 kPa vs 288.75 \"Safe\" (95,100 kN used for 115,170 kN)",
    "BRG-RW-TOTAL": "202.3 kPa vs 288.75 \"Safe\" (90,420 kN used)",
    "BRG-RW-EL": "140.7 kPa vs 195 \"Safe\" (vendor line load 93.3 kN/m, liquid moment only, lever arm 2.2 m, "
                 "30% increase)",
    "BRG-RW-WL": "93.1 kPa vs 187.5 \"Safe\" (wind shear used as the moment)",
    "SET-CENTRE": "38.86 mm \"Safe\" (dry case, 90,420 kN)",
    "SET-EDGE": "26.46 mm \"Safe\" (dry case, 90,420 kN; its own wet case gives 39.0 mm)",
    "SET-DIFF": "12.4 mm \"Safe\" (dry case)",
    "WIND-SLIDE": "FOS 5.18 \"Safe\" (721 kN used for 1190 kN)",
    "FTG-SHEAR": "0.42 vs 0.29 N/mm2 called \"Safe\"",
    "UPL-CBR": "ratio 1.24 (dry weights)",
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
        ids = [k for k in ("BRG-PAD-OPERATING", "BRG-PAD-HYDROTEST", "BRG-RW-TOTAL") if k in fail]
        if not ids:
            return
        c = max((fail[k] for k in ids), key=lambda x: x.demand / x.capacity)
        add(ids, "Tank pad bearing", "real",
            f"At footing level the full tank and its ringwall press up to {c.demand:.1f} kPa; the gross capacity "
            f"(SBC + soil above the level where the SBC is given) x factor is {c.capacity:.1f} kPa. The treated ground "
            f"must give about {a.v('sbc_net') * c.demand / c.capacity:.0f} kPa net, proven by plate load tests "
            "(IS 1888), or the gross capacity basis must be confirmed by the soil report.")

    def strip():
        ids = [k for k in ("BRG-RW-DL", "BRG-RW-EL", "BRG-RW-WL") if k in fail]
        if not ids:
            return
        parts = []
        for k in ids:
            c = fail[k]
            key = {"BRG-RW-EL": "seismic_bearing_increase", "BRG-RW-WL": "wind_bearing_increase"}.get(k)
            inc = a.opt(key) if key else 1.0
            need = c.demand / a.v("sbc_net")
            parts.append(f"{c.name}: {c.demand:.1f} kPa against {c.capacity:.1f} kPa ({a.v('sbc_net'):g} x {inc or 1:g})"
                         + (f"; it passes with an increase of {need - 1:.0%} or more" if key and need <= 1.5 else ""))
        add(ids, "Ringwall footing pressure", "input",
            "; ".join(parts) + ". IS 1893 (Part 1):2016 Table 1 allows 50 / 25 / 0% for soil type A / B / C; the "
            "soil report decides which applies. Otherwise widen the footing: the exact width that passes is on the "
            "check's card.")

    def settle():
        ids = [k for k in ("SET-CENTRE", "SET-EDGE", "SET-DIFF", "SET-IMM-EDGE", "SET-IMM-DIFF") if k in fail]
        if not ids:
            return
        vals = ", ".join(f"{fail[k].name.split(' (')[0].lower()} {fail[k].demand:.1f} / {fail[k].capacity:.0f} mm"
                         for k in ids)
        w = a.v("gwt_depth") < a.v("Df")
        add(ids, "Settlement", "input",
            f"{vals[0].upper() + vals[1:]} (value / limit). They follow from the soil values: Es "
            f"{(a.opt('Es') or 0) / 1000:g} MPa, Cc {a.opt('cc_layer')}, e0 {a.opt('e0_layer')}, and the water table "
            f"{a.v('gwt_depth'):g} m below ground" + (" (effective stresses, buoyant weights)" if w else "") +
            ". Confirm them from the soil report; a stiffer or thicker treated layer reduces the settlement.")

    def wind():
        ids = [k for k in ("WIND-SLIDE", "WIND-OT") if k in fail]
        if ids:
            add(ids, "Wind sliding and overturning", "real",
                "; ".join(f"{fail[k].name}: FOS {fail[k].demand:.2f} against {fail[k].capacity:g}" for k in ids)
                + ". A heavier foundation (wider or thicker footing) raises both.")

    def uplift():
        ids = [k for k in ("UPL-CBR", "UPL-PRESS", "UPL-TOTAL", "UPL-WIND") if k in fail]
        if not ids:
            return
        gw = a.v("gwt_depth")
        deep = a.v("Df") + 0.5
        add(ids, "Global uplift", "input",
            "; ".join(f"{fail[k].name}: {fail[k].demand:.2f} against {fail[k].capacity:g}" for k in ids)
            + f". Weights below the water table ({gw:g} m) are buoyant. Confirm the design water table from the soil "
              "report.", {"gwt_depth": round(deep, 2)} if gw < deep else None,
            f"Check with the water table {deep:g} m down" if gw < deep else "")

    for fn in (pad, strip, settle, wind, uplift):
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
                          ("uplift_mds", "Total uplift force as per tender document", "kN"),
                          ("uplift_vendor", "Total uplift force as per vendor report", "kN"),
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
        ("ANCH-J", "SEIS-SLIDE", "SEIS-SLIDE-CORR", "SEIS-SLIDE-EMPTY"),
        note="J above 1.54 means the tank needs mechanical anchorage (API 650 E.6.2.1.1.1); the bolts are the "
             "vendor's (GA), as in the issued calculation, and are not designed here.")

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
    sec("A.3", "Wind: IS 875-3 and vendor values, overturning and sliding with the tank empty", lines,
        ("WIND-OT", "WIND-SLIDE"), note="The higher of the IS 875 value and the vendor value is used.")

    # A.4 line loads
    lines = []
    from . import cal003 as K
    g = _safe(lambda: K.geometry(a))
    if g:
        den, beta, bst = K.line_load_factor(g)
        lines += [_line(x) for x in bst]
        if m:
            lines.append(_line(CalcStep("Seismic line load on the ringwall", "R_E", "M / (pi beta^2 a^2)",
                                        f"{m.value:.0f} / {den:.1f}", m.value / den, "kN/m", C.API650_E_MRW), "w_E"))
        wdd = _safe(lambda: K.wind(a))
        if wdd:
            lines.append(_line(CalcStep("Wind line load on the ringwall", "R_W", "M / (pi beta^2 a^2)",
                                        f"{wdd['Mw']:.0f} / {den:.1f}", wdd["Mw"] / den, "kN/m", C.STATICS), "w_W"))
    sec("A.4", "Line loads on the ringwall from the overturning moments", lines,
        note="a = outer radius of the ringwall; beta = 2/3 (1 - alpha^3) / (1 - alpha^2), alpha = inner / outer radius.")

    sec("A.5", "Ringwall footing: soil pressure on a 1 m strip, P/A + M/Z (DL + LL, + EL, + WL)", [],
        ("BRG-RW-DL", "BRG-RW-EL", "BRG-RW-WL"),
        note="Loads per metre: empty tank (vendor), ringwall, footing, soil over both projections, liquid on the "
             "inner half of the wall. The moment includes every eccentric load. The total pressure is compared with "
             "the net allowable, as in the issued calculation.")
    sec("A.5.3", "Footing slab: bending (M = q L^2 / 2) and one-way shear at d from the wall", [],
        ("FTG-FLEX", "FTG-SHEAR"))
    sec("A.6", "Ringwall: lateral pressure, hoop tension, hoop steel (PIP) and API 650 minimum", [],
        ("RW-HOOP", "RW-HOOP-MIN"))
    sec("A.7", "Ringwall: hoop steel to IS 456, minimum wall steel, thickness in tension", [],
        ("RW-HOOP-456", "RW-VERT", "RW-HORZ", "RW-TENSION"))
    sec("A.8", "Buoyancy and uplift: internal pressure, counterbalance, tank full", [],
        ("UPL-PRESS", "UPL-CBR", "UPL-TOTAL", "UPL-WIND"),
        note="Weights below the water table are buoyant.")
    sec("A.9", "Bearing pressure under the tank and the ringwall; settlement", [],
        ("BRG-PAD-HYDROTEST", "BRG-PAD-OPERATING", "BRG-RW-TOTAL", "SET-CENTRE", "SET-EDGE", "SET-DIFF"))
    lines = []
    imp = inp.meta.improvement or {}
    if fv("improve_depth") is not None:
        lines.append(_data("improve_depth", "Treated ground thickness below founding level", fv("improve_depth"), "m",
                           inp.values["improve_depth"].source))
    sec("9.4", "Bearing capacity of the treated ground", lines, ("BRG-SBC-SUPPORT",))
    sec("9.5", "Immediate settlement (Steinbrenner)", [], ("SET-IMM-EDGE", "SET-IMM-DIFF"))
    for key, cid, side in (("q_op", "BRG-RW-DL", "demand"), ("q_seis", "BRG-RW-EL", "demand"),
                           ("q_wind", "BRG-RW-WL", "demand"), ("Ast_ftg", "FTG-FLEX", "demand"),
                           ("As_ftg", "FTG-FLEX", "capacity"), ("tau_v", "FTG-SHEAR", "demand"),
                           ("As_hoop", "RW-HOOP", "demand"), ("sigma_ct", "RW-TENSION", "demand"),
                           ("q_pad", "BRG-PAD-OPERATING", "demand"), ("q_pad_h", "BRG-PAD-HYDROTEST", "demand"),
                           ("q_ring", "BRG-RW-TOTAL", "demand"), ("S_centre", "SET-CENTRE", "demand"),
                           ("S_edge", "SET-EDGE", "demand"), ("S_diff", "SET-DIFF", "demand"),
                           ("uplift_ratio", "UPL-CBR", "demand"), ("FS_slide", "SEIS-SLIDE", "demand"),
                           ("FS_slide_e", "SEIS-SLIDE-EMPTY", "demand"), ("FS_wind_ot", "WIND-OT", "demand"),
                           ("FS_wind_sl", "WIND-SLIDE", "demand"), ("q_sbc", "BRG-SBC-SUPPORT", "capacity")):
        c = checks.get(key and cid)
        if c is not None and getattr(c, side) is not None:
            vals[key] = float(getattr(c, side))
            _from_check(checks, cid, key, side, byk)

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

    allc = list(checks.values())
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
            "why": why_fail(inp, checks, (inp.meta.reference or "") == "issued-rev00")}
