"""Full design run for one tank foundation.

``run_design(inp)`` evaluates every check for the selected method. Each check
reads its inputs through an accessor that records which inputs it used, so the
result knows exactly which unverified or missing inputs it depends on.
"""
from __future__ import annotations

import dataclasses
import functools
import math
from typing import Any, Callable, Optional

from pydantic import BaseModel, Field

from ..core import clauses as C
from ..core.inputs import Units
from ..core.result import CalcStep, CheckResult, Status
from ..modules import anchorage as an
from ..modules import anchors_aci as aci
from ..modules import bearing as brg
from ..modules import footing as ftg
from ..modules import seismic as sei
from ..modules import settlement as st
from ..modules import stability as stab
from ..modules import quantities as qty
from ..modules import ringwall as rwm
from ..modules import weights as wts
from ..modules import wind as wnd
from .schema import FIELD_BY_KEY, METHODS

GW = 9.81  # kN/m3, water


# ------------------------------------------------------------------ input model
class FieldValue(BaseModel):
    value: Optional[float | str] = None
    verified: bool = False
    source: str = ""


class TableValue(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    verified: bool = False
    source: str = ""


class Meta(BaseModel):
    project_name: str = ""
    project_number: str = ""
    tank_id: str = ""
    revision: str = ""
    method: str = "ringwall_strip"
    method_notes: str = ""
    # Engineer's limits for the design search: {variable: {"allowed": bool, "min": x, "max": x}}
    limits: dict[str, dict[str, Any]] = Field(default_factory=dict)
    # Confirmations ticked by the user for the readiness badge: {key: True}
    confirmations: dict[str, bool] = Field(default_factory=dict)
    # Ground-improvement targets from the advisor (present SBC, target SBC, settlement factor, limits), when the
    # design rests on improved ground; used by the guide and the report
    improvement: Optional[dict[str, Any]] = None
    # Drawing-sheet details typed by the user (title block, elevations, coordinates, own notes). Printed on the
    # drawings as given; never used by a check. Keys: client, consultant, contractor, epc, doc_no, drawn, checked,
    # approved, dept, date, rev_desc, fgl_el, hpp_el, slope, leak_pipes_deg, ring_drain_w, n_tanks,
    # coordinates [{tank, N, E}], reference_drawings [str], notes [str]
    drawing: dict[str, Any] = Field(default_factory=dict)
    # Set on a reference design that was issued with its own calculation ("issued-rev00"): the calculation in
    # issued format then lists the issued value of each line beside the value calculated here. Never used by a check.
    reference: str = ""
    # Engineer's explanations accepted for failing checks (design/explanation.py): [{cause, text, date, changes}].
    # Each changed input carries the explanation as its source; the explanations are printed in the reports.
    explanations: list[dict[str, Any]] = Field(default_factory=list)


class DesignInput(BaseModel):
    meta: Meta = Field(default_factory=Meta)
    values: dict[str, FieldValue] = Field(default_factory=dict)
    shell_courses: TableValue = Field(default_factory=TableValue)
    soil_layers: TableValue = Field(default_factory=TableValue)


class Missing(Exception):
    def __init__(self, keys: list[str]):
        super().__init__(", ".join(keys))
        self.keys = keys


def validate_inputs(inp: DesignInput) -> dict[str, str]:
    """Return {key: error} for values that break their field's rules."""
    errs: dict[str, str] = {}
    for key, fv in inp.values.items():
        fd = FIELD_BY_KEY.get(key)
        if fd is None or fv.value is None or fv.value == "":
            continue
        if fd.kind == "choice":
            if fv.value not in fd.choices:
                errs[key] = f"must be one of {', '.join(fd.choices)}"
            continue
        try:
            x = float(fv.value)
        except (TypeError, ValueError):
            errs[key] = "not a number"
            continue
        if not math.isfinite(x):
            errs[key] = "not a finite number"
        elif fd.kind == "positive" and x <= 0:
            errs[key] = "must be greater than 0"
        elif fd.kind in ("nonneg", "int") and x < 0:
            errs[key] = "must be 0 or more"
        elif fd.kind == "int" and x != int(x):
            errs[key] = "must be a whole number"
        elif fd.kind == "fraction" and not 0 <= x < 0.5:
            errs[key] = "must be in [0, 0.5)"
        elif fd.needs_source_if_not is not None and x != fd.needs_source_if_not and not fv.source.strip():
            errs[key] = f"a value other than {fd.needs_source_if_not} needs a documented source"
    return errs


class Acc:
    """Input accessor for one check: records used, unverified and missing keys."""

    def __init__(self, inp: DesignInput, errors: dict[str, str]):
        self.inp = inp
        self.errors = errors
        self.used: set[str] = set()

    def v(self, key: str) -> float:
        self.used.add(key)
        fv = self.inp.values.get(key)
        if fv is None or fv.value is None or fv.value == "" or key in self.errors:
            raise Missing([key])
        return fv.value if FIELD_BY_KEY[key].kind == "choice" else float(fv.value)  # type: ignore[return-value]

    def opt(self, key: str) -> Optional[float]:
        try:
            return self.v(key)
        except Missing:
            self.used.discard(key)
            return None

    def table(self, name: str) -> list[dict]:
        self.used.add(name)
        tv: TableValue = getattr(self.inp, name)
        if not tv.rows:
            raise Missing([name])
        return tv.rows

    @property
    def unverified(self) -> list[str]:
        out = []
        for k in sorted(self.used):
            if k in ("shell_courses", "soil_layers"):
                if not getattr(self.inp, k).verified:
                    out.append(k)
            else:
                fv = self.inp.values.get(k)
                if fv is not None and not fv.verified:
                    out.append(k)
        return out


# ------------------------------------------------------------------ derived quantities
def gw(a: Acc) -> float:
    """Unit weight of water: the input if given, else 9.81 kN/m3."""
    v = a.opt("gamma_w")
    return v if v else GW


def gammaL(a: Acc) -> float:
    return Units.density_to_unit_weight(a.v("rho"))


def shell(a: Acc) -> wts.ShellResult:
    rows = a.table("shell_courses")
    try:
        ca_all = a.opt("shell_ca") or 0.0
        courses = [wts.ShellCourse(i + 1, float(r["height_m"]), float(r["thickness_mm"]),
                                   max(float(r.get("ca_mm") or 0.0), ca_all)) for i, r in enumerate(rows)]
    except (KeyError, TypeError) as e:
        raise ValueError(f"Shell course table incomplete: {e}") from e
    res = wts.shell_weights(a.v("D"), courses, a.v("steel_gamma"))
    H = a.v("H_shell")
    if not math.isclose(res.total_height_m, H, abs_tol=0.01):
        raise ValueError(f"Shell courses sum to {res.total_height_m:.3f} m but shell height is {H} m")
    return res


def Wf(a: Acc) -> float:
    v = a.opt("bottom_weight")
    if v:
        return v                                               # vendor bottom plate weight
    return wts.bottom_plate_weight(a.v("bottom_plate_dia"), a.v("bottom_plate_t"), a.v("steel_gamma")).value


def Wp(a: Acc) -> float:
    return wts.product_weight(a.v("D"), a.v("HL"), gammaL(a)).value


def masses(a: Acc) -> sei.LiquidMasses:
    return sei.effective_masses(a.v("D"), a.v("HL"), Wp(a))


def _vendor_max(step: CalcStep, a: Acc, key: str) -> CalcStep:
    """The higher of the computed value and the vendor's, when the vendor gives one."""
    v = a.opt(key)
    if v is None or v <= step.value:
        return step if v is None else dataclasses.replace(step, note=(step.note + "; " if step.note else "")
                                                          + f"higher than the vendor value {v:g}")
    return dataclasses.replace(step, value=v, substitution=f"max({step.value:.1f}, vendor {v:g})",
                               note="vendor value, higher than the computed one")


def uplift(a: Acc) -> CalcStep:
    """Design uplift: the higher of the tender / MDS value and the vendor report total, when both are given."""
    t, v = a.opt("uplift_mds"), a.opt("uplift_vendor")
    if t is None and v is None:
        a.v("uplift_mds")                        # records the missing input
        return CalcStep("Design uplift", "W_up", "input", "missing", 0.0, "kN", C.VENDOR)
    if v is None:
        return CalcStep("Design uplift (tender / MDS)", "W_up", "input", f"{t:g}", t, "kN", C.VENDOR)
    if t is None:
        return CalcStep("Total uplift force as per vendor report", "W_up", "input", f"{v:g}", v, "kN", C.VENDOR)
    u = max(t, v)
    return CalcStep("Design uplift: higher of tender and vendor report", "W_up", "max(tender, vendor report)",
                    f"max({t:g}, {v:g})", u, "kN", C.VENDOR,
                    note="both the same" if t == v else ("vendor report governs" if v > t else "tender value governs"))


def Mrw(a: Acc) -> CalcStep:
    m, s = masses(a), shell(a)
    return _vendor_max(sei.ringwall_moment(a.v("Ai"), a.v("Ac"), m.Wi, m.Xi, s.total_weight_kN, s.cg_m,
                                           a.v("roof_weight"), a.v("roof_cg"), m.Wc, m.Xc), a, "seismic_moment_vendor")


def Ms(a: Acc) -> CalcStep:
    m, s = masses(a), shell(a)
    xis, xcs = sei.slab_heights(a.v("D"), a.v("HL"))
    return sei.slab_moment(a.v("Ai"), a.v("Ac"), m.Wi, xis.value, s.total_weight_kN, s.cg_m,
                           a.v("roof_weight"), a.v("roof_cg"), m.Wc, xcs.value)


def base_shear(a: Acc) -> CalcStep:
    m, s = masses(a), shell(a)
    return _vendor_max(sei.base_shear(a.v("Ai"), a.v("Ac"), s.total_weight_kN, a.v("roof_weight"), Wf(a), m.Wi, m.Wc),
                       a, "seismic_shear_vendor")


def shell_roof_kN(a: Acc) -> float:
    return shell(a).total_weight_kN + a.v("roof_weight")


def J(a: Acc) -> an.JResult:
    D, HL, Av = a.v("D"), a.v("HL"), a.v("Av")
    Ge = a.v("rho") / 1000.0 * (1.0 - 0.4 * Av)
    wa = an.annulus_resistance(a.v("annular_t"), a.v("annular_Fy"), HL, D, Ge)
    wt = shell_roof_kN(a) / (math.pi * D) * 1000.0
    wint = a.v("design_pressure") * D / 4.0 * 1000.0
    r = an.anchorage_ratio(Mrw(a).value, D, wt, Av, wa.value, wint)
    return an.JResult(r.J, r.wa_N_m, r.classification, [wa] + r.steps)


def wind_calc(a: Acc) -> list[CalcStep]:
    vz = wnd.design_wind_speed(a.v("Vb"), a.v("k1"), a.v("k2"), a.v("k3"), a.v("k4"))
    pz, pd = wnd.design_pressure(vz.value, a.v("Kd"), a.v("Ka"), a.v("Kc"))
    F, M = wnd.tank_wind_load(pd.value, a.v("Cf"), a.v("D"), a.v("H_shell"))
    return [vz, pz, pd, F, M]


def wind_action(a: Acc, which: str) -> CalcStep:
    """The higher of the IS 875-3 value and the vendor value (both are needed when the vendor gives one).
    which = 'moment' | 'shear'."""
    vend_key = "wind_moment" if which == "moment" else "wind_shear"
    v = a.opt(vend_key)
    try:
        steps = wind_calc(a)
    except Missing as m:
        raise Missing(([] if v is not None else [vend_key]) + m.keys) from None
    s = steps[4] if which == "moment" else steps[3]
    sym, unit = ("Mw", "kNm") if which == "moment" else ("Fw", "kN")
    if v is None:
        return dataclasses.replace(s, note="computed to IS 875-3 (no vendor value)")
    used = max(s.value, v)
    return CalcStep(f"Wind {which} used: higher of IS 875 and vendor", sym, "max(IS 875, vendor)",
                    f"max({s.value:.1f}, {v})", used, unit, C.IS875_F,
                    note="vendor value" if v >= s.value else "IS 875-3 value (higher than the vendor's)")


def below_ground(a: Acc) -> float:
    """Depth of the wall below ground (FGL to the top of the footing, or to the wall base if it has none)."""
    if method_of(a) in WALL_ONLY:
        return min(a.v("Df"), a.v("wall_h"))
    return max(a.v("Df") - a.v("footing_D"), 0.0)


def hoop(a: Acc) -> dict:
    """Governing (operating vs hydrotest) service hoop tension and its steps."""
    D, h, K, gs = a.v("D"), a.v("wall_h"), a.v("K_lateral"), a.v("gamma_soil")
    hb = below_ground(a)
    op = rwm.hoop_tension(K, gammaL(a) * a.v("HL"), gs, h, D, hb)
    hy = rwm.hoop_tension(K, gw(a) * a.v("HL_hydro"), gs, h, D, hb)
    gov, case = (op, "Operating") if op[1].value >= hy[1].value else (hy, "Hydrotest")
    As = rwm.bars_area(a.v("hoop_bar_count"), a.v("hoop_bar_dia"))
    return {"steps": gov, "T": gov[1].value, "case": case, "As": As}


# ------------------------------------------------------------------ ringwall geometry
@dataclasses.dataclass
class Comp:
    name: str
    area: float      # m2 per m of wall
    x: float         # m from inner edge of footing
    ztop: float      # depth below FGL (m), may be negative
    zbot: float
    gamma: float

    def weight(self, gwt: Optional[float], g_w: float = GW) -> float:
        w = self.area * self.gamma
        if gwt is not None and self.zbot > gwt:
            frac = (self.zbot - max(self.ztop, gwt)) / (self.zbot - self.ztop)
            w -= g_w * self.area * frac
        return w


WALL_ONLY = ("ringwall", "piled_ringwall")   # ringwall with no separate footing


def method_of(a: Acc) -> str:
    return a.inp.meta.method


def ringwall(a: Acc) -> dict:
    t, hw, Df = a.v("wall_t"), a.v("wall_h"), a.v("Df")
    if method_of(a) in WALL_ONLY:
        # the wall bears (or sits on piles) directly: no footing, no soil over a projection
        b, Dft, inner, hs = t, 0.0, 0.0, 0.0
    else:
        b, Dft = a.v("footing_b"), a.v("footing_D")
        # soil over the outer projection: from the top of the footing up to FGL, always from the geometry, so it
        # follows any change of founding depth or footing thickness
        inner, hs = a.v("inner_proj"), max(Df - Dft, 0.0)
    gc, gs = a.v("gamma_c"), a.v("gamma_soil")
    outer = b - t - inner
    if outer < -1e-9:
        raise ValueError(f"Inner projection {inner} m + wall {t} m exceeds footing width {b} m")
    outer = max(outer, 0.0)
    xw = inner + t / 2.0
    top_ftg = Df - Dft
    comps = [
        Comp("ringwall", t * hw, xw, top_ftg - hw, top_ftg, gc),
        Comp("footing", b * Dft, b / 2.0, top_ftg, Df, gc),
        # pad fill inside the ring rises to the top of the ringwall (tank bottom level)
        Comp("soil (inner)", inner * hw, inner / 2.0, top_ftg - hw, top_ftg, gs),
        Comp("soil (outer)", outer * hs, inner + t + outer / 2.0, top_ftg - hs, top_ftg, gs),
    ]
    comps = [c for c in comps if c.area > 0]
    return {"b": b, "t": t, "inner": inner, "outer": outer, "xw": xw, "Dft": Dft, "hs": hs, "Df": Df,
            "comps": comps, "gc": gc, "gs": gs}


def ring_total(a: Acc, rw: dict, names: Optional[set[str]] = None, buoyant: bool = False) -> float:
    D = a.v("D")
    gwt = a.v("gwt_depth") if buoyant else None
    tot = 0.0
    for c in rw["comps"]:
        if names and c.name not in names:
            continue
        perim = math.pi * (D + 2.0 * (c.x - rw["xw"]))
        tot += c.weight(gwt, gw(a)) * perim
    return tot


def ring_action(a: Acc) -> bool:
    """Closed circular ringwall: the eccentric moment of the strip loads is taken by ring bending (default)."""
    if method_of(a) not in ("ringwall_strip", "ringwall"):
        return False
    return str(a.opt("rw_pressure") or "uniform (ring action)").startswith("uniform")


def strip_eccentric_moment(a: Acc, case: str) -> tuple[float, float, float, list[CalcStep]]:
    """Twisting couple per metre m = P e about the footing centre line, for ring-action design."""
    rw = ringwall(a)
    D, xw, b = a.v("D"), rw["xw"], rw["b"]
    loads: list[tuple[str, float, float]] = [("shell + roof DL", shell_roof_kN(a) / (math.pi * D), xw)]
    liq_w = rw["t"] / 2.0 + rw["inner"]
    if case == "hydrotest":
        loads.append(("hydrotest water on inner strip", gw(a) * a.v("HL_hydro") * liq_w, liq_w / 2.0))
    else:
        loads.append(("liquid on inner strip", gammaL(a) * a.v("HL") * liq_w, liq_w / 2.0))
    for c in rw["comps"]:
        loads.append((c.name, c.area * c.gamma, c.x))
    if case == "seismic":
        loads.append(("seismic Mrw line load 1.273 Mrw/D^2", 1.273 * Mrw(a).value / D ** 2, xw))
    P = sum(w for _, w, _ in loads)
    xbar = sum(w * x for _, w, x in loads) / P
    e = xbar - b / 2.0
    steps = [CalcStep("Vertical load on strip", "P", "sum of line loads",
                      "; ".join(f"{n} {w:.1f}" for n, w, _ in loads), P, "kN/m", C.STATICS),
             CalcStep("Eccentricity of P from the footing centre", "e", "x_bar - b/2 (negative = towards the tank)",
                      f"{xbar:.3f} - {b / 2:.3f}", e, "m", C.STATICS),
             CalcStep("Twisting couple per metre of ring", "m", "P e", f"{P:.1f} x {e:.3f}", P * e, "kNm/m", C.STATICS)]
    return P, e, P * e, steps


def c_ring_bending(a: Acc) -> CheckResult:
    """RW-RING: the closed ring carries the strip eccentricity as ring bending M = m R (hoop stress varying over the
    height of the section). Inward eccentricity puts the bottom of the footing in hoop tension (footing bottom
    circumferential bars); outward puts the top of the ringwall in tension (wall hoops, net of the hoop tension)."""
    if not ring_action(a):
        return CheckResult("RW-RING", "Ring bending from strip eccentricity", None, None, "<=", "mm2", C.RING_TWIST,
                           "Operating", missing_inputs=["not used: soil pressure taken as eccentric (free strip)"])
    rw = ringwall(a)
    D, b, t, Dft = a.v("D"), rw["b"], rw["t"], rw["Dft"]
    hw = a.v("wall_h")
    H = hw + Dft
    R = D / 2.0 + (b / 2.0 - rw["xw"])        # radius of the footing centre line
    cover, fck, fy = a.v("cover"), a.v("fck"), a.v("fy")
    worst: Optional[CheckResult] = None
    for case, lf_key in (("operating", "lf_static"), ("hydrotest", "lf_static"), ("seismic", "lf_seismic")):
        P, e, m, steps = strip_eccentric_moment(a, case)
        M = abs(m) * R
        Mu = a.v(lf_key) * M
        inward = e < 0
        if inward:     # tension at the footing bottom: circumferential bars across the footing width
            dd, sp = a.v("dist_bar_dia"), a.v("dist_spacing")
            nbar = math.floor(max(b * 1000 - 2 * cover - dd, 0) / sp) + 1
            As_prov = nbar * math.pi * dd ** 2 / 4
            bc = t * 1000                        # compression at the top, in the wall
            d = H * 1000 - cover - dd / 2
            prov = CalcStep("Hoop steel provided (footing bottom)", "As,prov", "n pi phi^2 / 4, bars across the footing",
                            f"{nbar} x pi x {dd:g}^2 / 4", As_prov, "mm2", C.IS456_FLEX)
            where = "bottom of the footing"
        else:          # tension at the top of the wall: hoops left over after the liquid hoop tension
            hd, hn = a.v("hoop_bar_dia"), a.v("hoop_bar_count")
            h = hoop(a)
            hoop_req = rwm.hoop_steel_required(a.v("lf_static") * h["T"], a.v("fy")).value
            As_prov = max(hn * math.pi * hd ** 2 / 4 / 2 - hoop_req / 2, 0.0)
            bc = b * 1000
            d = H * 1000 - cover - hd / 2
            prov = CalcStep("Hoop steel left in the upper half", "As,prov",
                            "(hoops in the upper half) - (half the hoop-tension steel)",
                            f"{hn:g} x pi x {hd:g}^2 / 4 / 2 - {hoop_req:.0f} / 2", As_prov, "mm2", C.IS456_FLEX)
            where = "top of the ringwall"
        Ast = ftg.ast_required(Mu, fck, fy, bc, d)
        steps = steps + [
            CalcStep("Ring radius (footing centre line)", "R", "D/2 + (b/2 - x_wall)", f"{D / 2:.3f} + ({b / 2:.3f} - {rw['xw']:.3f})",
                     R, "m", C.STATICS),
            CalcStep("Ring bending moment", "M", "|m| R", f"{abs(m):.1f} x {R:.3f}", M, "kNm", C.RING_TWIST),
            CalcStep("Factored moment", "Mu", "gamma_f M", f"{a.v(lf_key)} x {M:.0f}", Mu, "kNm", C.IS456_LOADS),
            CalcStep("Ring section", "b x d", "compression width x effective depth",
                     f"{bc:.0f} x {d:.0f} (tension at the {where})", d, "mm", C.STATICS),
            CalcStep("Hoop steel required", "Ast,req", "0.5 fck/fy [1 - sqrt(1 - 4.6 Mu/(fck b d^2))] b d",
                     f"fck = {fck}, fy = {fy}, Mu = {Mu:.0f}, b = {bc:.0f}, d = {d:.0f}", Ast, "mm2", C.IS456_FLEX),
            prov]
        r = _chk("RW-RING", "Ring bending from strip eccentricity", Ast, As_prov, "<=", "mm2", C.RING_TWIST,
                 case.capitalize(), steps,
                 (["More / larger circumferential bars at the footing bottom", "Centre the footing under the load "
                   "(less inner or more outer projection changes e)"] if inward else
                  ["More / larger hoop bars in the ringwall", "Centre the footing under the load"]) if Ast > As_prov else [])
        if worst is None or (r.utilisation or 0) > (worst.utilisation or 0):
            worst = r
    assert worst is not None
    return worst


def strip_pressure(a: Acc, case: str) -> tuple[float, float, float, list[CalcStep]]:
    """Gross pressure under the footing strip for a load case.
    Returns (q_max, q_min, P, steps)."""
    rw = ringwall(a)
    D, xw, b = a.v("D"), rw["xw"], rw["b"]
    loads: list[tuple[str, float, float]] = []
    loads.append(("shell + roof DL", shell_roof_kN(a) / (math.pi * D), xw))
    liq_w = rw["t"] / 2.0 + rw["inner"]
    if case == "hydrotest":
        loads.append(("hydrotest water on inner strip", gw(a) * a.v("HL_hydro") * liq_w, liq_w / 2.0))
    else:
        loads.append(("liquid on inner strip", gammaL(a) * a.v("HL") * liq_w, liq_w / 2.0))
    for c in rw["comps"]:
        loads.append((c.name, c.area * c.gamma, c.x))
    steps = []
    if case == "seismic":
        mrw = Mrw(a).value
        wm = 1.273 * mrw / D ** 2
        loads.append(("seismic Mrw line load 1.273 Mrw/D^2", wm, xw))
        steps.append(CalcStep("Line load from Mrw", "w_M", "1.273 Mrw / D^2", f"1.273 x {mrw:.0f} / {D}^2",
                              wm, "kN/m", C.STATICS))
    P = sum(w for _, w, _ in loads)
    xbar = sum(w * x for _, w, x in loads) / P
    e = xbar - b / 2.0
    if ring_action(a):
        qmax = qmin = P / b
        steps.append(CalcStep("Vertical load on strip", "P", "sum of line loads",
                              "; ".join(f"{n} {w:.1f}" for n, w, _ in loads), P, "kN/m", C.STATICS))
        steps.append(CalcStep("Eccentricity", "e", "x_bar - b/2", f"{xbar:.3f} - {b / 2:.3f}", e, "m", C.STATICS,
                              note="taken by the closed ring (RW-RING), not by uneven soil pressure"))
        steps.append(CalcStep("Gross pressure (ring action)", "q", "P / b", f"{P:.1f} / {b}", qmax, "kPa", C.STATICS))
        return qmax, qmin, P, steps
    if abs(e) <= b / 6.0:
        qmax, qmin = P / b * (1 + 6 * abs(e) / b), P / b * (1 - 6 * abs(e) / b)
        form = "P/b (1 + 6e/b)"
    else:
        qmax, qmin = 2.0 * P / (3.0 * (b / 2.0 - abs(e))), 0.0
        form = "2P / (3 (b/2 - e))  [partial contact]"
    steps.append(CalcStep("Vertical load on strip", "P", "sum of line loads",
                          "; ".join(f"{n} {w:.1f}" for n, w, _ in loads), P, "kN/m", C.STATICS))
    steps.append(CalcStep("Eccentricity", "e", "x_bar - b/2", f"{xbar:.3f} - {b / 2:.3f}", e, "m", C.STATICS))
    steps.append(CalcStep("Max gross pressure", "q_max", form, f"P = {P:.1f}, b = {b}, e = {e:.3f}",
                          qmax, "kPa", C.STATICS))
    return qmax, qmin, P, steps


# ------------------------------------------------------------------ settlement (cached)
@functools.lru_cache(maxsize=256)
def _settle(q_net: float, D: float, Es: float, nu: float, layers_key: tuple, pad_Df: float,
            gwt: float, elastic_key: tuple) -> tuple[float, float, float, float]:
    if elastic_key:
        ic_v, ie_v = st.immediate_layered(q_net, D, list(elastic_key))
    else:
        ic, ie = st.immediate_flexible_circle(q_net, D, Es, nu)
        ic_v, ie_v = ic.value, ie.value
    layers = [st.SoilLayer(**dict(l)) for l in layers_key]
    cons_c = cons_e = 0.0
    if any(l.compressible for l in layers):
        r = st.consolidation(q_net, D, layers, pad_Df, gwt)
        cons_c, cons_e = r.centre_mm, r.edge_mm
    return ic_v, ie_v, cons_c, cons_e


def load_area(a: Acc) -> tuple[float, float, float, str]:
    """(diameter, gross pressure, founding depth, label) of the loaded circle for settlement."""
    Wt = settle_tank_load(a)
    if method_of(a) == "raft":
        from .methods import raft
        rf = raft(a)
        W = Wt + rf["W"]
        return rf["Dr"], W / rf["A"], rf["Df"], "raft"
    D = a.v("D")
    return D, Wt / (math.pi / 4 * D ** 2), a.v("pad_Df"), "tank pad"


def settle_tank_load(a: Acc) -> float:
    """Sustained tank load for settlement: the input if given, else the vendor operating weight."""
    if "settle_load" in a.errors:
        raise Missing(["settle_load"])
    v = a.opt("settle_load")
    return v if v is not None else Units.tonne_to_kN(a.v("operating_t"))


def settlement(a: Acc) -> dict:
    D, q_pad, Dfl, where = load_area(a)
    q_net = q_pad - a.v("gamma_soil") * Dfl
    layers, elastic = [], []
    for i, r in enumerate(a.table("soil_layers")):
        def num(k, default=None):
            x = r.get(k)
            return default if x in (None, "") else float(x)
        comp = str(r.get("compressible", "0")).strip().lower() in ("1", "true", "yes", "y")
        elastic.append((num("thickness_m"), num("Es"), num("nu")))
        layers.append(tuple(sorted({
            "name": str(r.get("name") or f"L{i + 1}"), "thickness_m": num("thickness_m"),
            "gamma_kN_m3": num("gamma"), "gamma_sat_kN_m3": num("gamma_sat"), "compressible": comp,
            "Cc": num("Cc"), "Cr": num("Cr"), "e0": num("e0"), "sigma_p_kPa": num("sigma_p"),
        }.items())))
    layered = all(e[1] is not None and e[2] is not None for e in elastic)
    Es, nu = (0.0, 0.0) if layered else (a.v("Es"), a.v("nu"))
    ic, ie, cc, ce = _settle(q_net, D, Es, nu, tuple(layers), Dfl, a.v("gwt_depth"),
                             tuple(elastic) if layered else ())
    return {"q_pad": q_pad, "q_net": q_net, "D_load": D, "Df_load": Dfl, "where": where, "imm_c": ic, "imm_e": ie, "cons_c": cc, "cons_e": ce,
            "centre": ic + cc, "edge": ie + ce,
            "imm_method": "layered (Steinbrenner sum, per-layer Es, rigid below last layer)" if layered
            else "homogeneous half-space (single Es; upper bound)"}


# ------------------------------------------------------------------ checks
def _chk(check_id: str, name: str, demand, capacity, comp: str, unit: str, clause, case: str,
         steps: list[CalcStep], actions: Optional[list[str]] = None, extra_unverified=()) -> CheckResult:
    return CheckResult(check_id, name, demand, capacity, comp, unit, clause, case, steps=steps,
                       unverified_inputs=list(extra_unverified), corrective_actions=actions or [])


def c_bearing_strip(case: str, inc_key: Optional[str]) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        qmax, _, _, steps = strip_pressure(a, case)
        inc = a.v(inc_key) if inc_key else 1.0
        src = a.inp.values[inc_key].source if inc_key else ""
        allow = brg.gross_allowable(a.v("sbc_net"), a.v("gamma_soil"), a.v("Df"), inc, src)
        steps.append(CalcStep("Gross allowable", "q_ga", "k x SBC_net + gamma Df",
                              f"{inc} x {a.v('sbc_net')} + {a.v('gamma_soil')} x {a.v('Df')}", allow.value_kPa,
                              "kPa", C.IS6403_BC))
        r = brg.bearing_check(f"BRG-RW-{case.upper()}", brg.Pressure(qmax, "gross"), allow,
                              case.capitalize(), steps)
        r.name = f"Ringwall footing bearing, {case}"
        return r
    return fn


def c_pad(case: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        D = a.v("D")
        W = Units.tonne_to_kN(a.v("operating_t" if case == "operating" else "hydrotest_t"))
        q = W / (math.pi / 4 * D ** 2)
        inc = a.v("hydro_bearing_increase") if case == "hydrotest" else 1.0
        src = a.inp.values["hydro_bearing_increase"].source if case == "hydrotest" else ""
        allow = brg.gross_allowable(a.v("sbc_net"), a.v("gamma_soil"), a.v("pad_Df"), inc, src)
        steps = [CalcStep("Tank pad pressure", "q_pad", "W / (pi D^2 / 4)", f"{W:.0f} / (pi x {D}^2 / 4)",
                          q, "kPa", C.STATICS),
                 CalcStep("Gross allowable", "q_ga", "k x SBC_net + gamma Df_pad",
                          f"{inc} x {a.v('sbc_net')} + {a.v('gamma_soil')} x {a.v('pad_Df')}",
                          allow.value_kPa, "kPa", C.IS6403_BC)]
        r = brg.bearing_check(f"BRG-PAD-{case.upper()}", brg.Pressure(q, "gross"), allow, case.capitalize(), steps)
        r.name = f"Tank pad bearing, {case}"
        r.corrective_actions = ["Ground improvement under the tank pad (stone columns, DSM, preloading)",
                                "Replace / densify the founding layer",
                                "Piled raft or piled ringwall foundation"] if r.numeric_pass is False else []
        return r
    return fn


def presumptive_sbc_check(a: Acc) -> CheckResult:
    return CheckResult("BRG-SBC-SUPPORT", "Presumptive SBC to be confirmed by soil investigation", None, None, "<=",
                       "kPa", C.IS6403_BC, "Soil parameters",
                       missing_inputs=[f"soil investigation (IS 1892) to confirm the presumptive net SBC "
                                       f"{a.v('sbc_net'):.0f} kPa before construction"])


def report_sbc_check(a: Acc) -> Optional[CheckResult]:
    """SBC from the soil report: the IS 6403 cross-check runs when c and phi are given, else it is listed as not done."""
    if a.opt("sbc_basis") != "soil report" or (a.opt("cohesion") is not None and a.opt("phi") is not None):
        return None
    return CheckResult("BRG-SBC-SUPPORT", "SBC from the soil report: IS 6403 cross-check", None, None, "<=", "kPa",
                       C.IS6403_BC, "Soil parameters",
                       missing_inputs=[f"cohesion c and friction angle phi from the soil report, to cross-check its net "
                                       f"SBC {a.v('sbc_net'):.0f} kPa by IS 6403 (optional)"])


def c_sbc_support(a: Acc) -> CheckResult:
    if str(a.opt("sbc_basis") or "").startswith("presumptive"):
        return presumptive_sbc_check(a)
    rep = report_sbc_check(a)
    if rep is not None:
        return rep
    if a.opt("sbc_basis") == "improved" and a.opt("plt_sbc") is not None:
        return _chk("BRG-SBC-SUPPORT", "Improved-ground SBC proven by plate load tests (IS 1888)", a.v("sbc_net"),
                    a.v("plt_sbc"), "<=", "kPa", C.IS6403_BC, "Soil parameters",
                    [CalcStep("Net SBC used in the design", "q_design", "design input", "", a.v("sbc_net"), "kPa", C.IS6403_BC),
                     CalcStep("Net SBC proven by plate load tests", "q_test", "lowest test result, IS 1888", "",
                              a.v("plt_sbc"), "kPa", C.IS6403_BC)],
                    ["Further improvement and re-test", "Lower the design SBC and resize the foundation"]
                    if a.v("sbc_net") > a.v("plt_sbc") else [])
    if a.opt("sbc_basis") == "improved":
        return CheckResult("BRG-SBC-SUPPORT", "Improved-ground SBC confirmed by plate load tests", None, None, "<=",
                           "kPa", C.IS6403_BC, "Soil parameters",
                           missing_inputs=[f"plate load test confirmation (IS 1888) of the improved-ground net SBC "
                                           f"{a.v('sbc_net'):.0f} kPa: required before construction"])
    rw = ringwall(a)
    b, Df, gwt = rw["b"], rw["Df"], a.v("gwt_depth")
    gamma, gsat = a.v("gamma_soil"), a.v("gamma_sat")
    if gwt >= Df + b:
        W = 1.0
    elif gwt <= Df:
        W = 0.5
    else:
        W = 0.5 + 0.5 * (gwt - Df) / b
    g_above = gamma if gwt >= Df else (gamma * gwt + (gsat - gw(a)) * (Df - gwt)) / Df if Df > 0 else gamma
    r = brg.is6403_strip(b, Df, gamma, a.v("cohesion"), a.v("phi"), a.v("shear_mode"), a.v("fs_bearing"),
                         water_factor=W, gamma_above=g_above)
    chk = brg.sbc_consistency_check(a.v("sbc_net"), r)
    chk.name = ("Design SBC supported by IS 6403 shear capacity (under ringwall footing)" if rw["Dft"] > 0
                else "Design SBC supported by IS 6403 shear capacity (under the ringwall)")
    return chk


def c_footing(kind: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        rw = ringwall(a)
        worst: Optional[CheckResult] = None
        for case, lf_key in (("operating", "lf_static"), ("seismic", "lf_seismic")):
            qmax, _, _, psteps = strip_pressure(a, case)
            p_net = qmax - rw["gc"] * rw["Dft"] - rw["gs"] * rw["hs"]
            fi = ftg.FootingInput(width_m=rw["b"], thickness_m=rw["Dft"], wall_thickness_m=rw["t"],
                                  p_net_kPa=p_net, fck=a.v("fck"), fy=a.v("fy"), cover_mm=a.v("cover"),
                                  bar_dia_mm=a.v("bar_dia"), spacing_mm=a.v("spacing"),
                                  load_factor=a.v(lf_key), inner_projection_m=rw["inner"],
                                  outer_projection_m=rw["outer"])
            flex, shear = ftg.design_footing(fi, case.capitalize())
            r = flex if kind == "flex" else shear
            r.steps = psteps + [CalcStep("Net upward pressure", "p_net", "q_max - gamma_c D_f - gamma_s h_s",
                                         f"{qmax:.1f} - {rw['gc']} x {rw['Dft']} - {rw['gs']} x {rw['hs']}",
                                         p_net, "kPa", C.STATICS)] + r.steps
            if worst is None or (r.utilisation or 0) > (worst.utilisation or 0):
                worst = r
        assert worst is not None
        worst.name = "Footing bottom steel (governing case)" if kind == "flex" else \
            "Footing one-way shear (governing case)"
        return worst
    return fn


def c_j(a: Acc) -> CheckResult:
    j = J(a)
    return _chk("ANCH-J", "Anchorage ratio J, unanchored tank", j.J, 1.54, "<=", "-", C.API650_E_J,
                "Seismic", j.steps, ["Provide mechanical anchorage"] if j.J > 1.54 else [])


def c_slide(a: Acc) -> CheckResult:
    return _sliding_with_anchors(a, _seis_friction(a), "seismic")


def _seis_friction(a: Acc) -> CheckResult:
    s = shell(a)
    V = base_shear(a)
    Vs = sei.sliding_resistance(a.v("mu"), s.total_weight_kN, a.v("roof_weight"), Wf(a), Wp(a), a.v("Av"))
    return _chk("SEIS-SLIDE", "Seismic sliding", V.value, Vs.value, "<=", "kN", C.API650_E_SLIDE, "Seismic",
                [V, Vs], ["Provide shear keys or anchorage designed for shear",
                          "Confirm base friction coefficient with test data"] if V.value > Vs.value else [])


def anchor_allow(a: Acc) -> float:
    """Allowable tension per anchor. A value taken from API 650 Table 5.21 follows the bolt size and grade now in
    the design; a value typed by the engineer is used as given."""
    fv = a.inp.values.get("anchor_allow")
    if fv is not None and "API 650 Table 5.21" in str(fv.source):
        from .standards import anchor_allow_api
        v = anchor_allow_api(a.v("anchor_dia"), a.v("anchor_fy"))
        if v is not None:
            a.used.add("anchor_allow")
            return v
    return a.v("anchor_allow")


def sigma_ct_allow(a: Acc) -> float:
    """Permissible direct tension. A value taken from IS 3370-2 Table 1 follows the concrete grade now in the design;
    a value typed by the engineer is used as given."""
    fv = a.inp.values.get("sigma_ct_allow")
    if fv is not None and "IS 3370-2 Table 1" in str(fv.source):
        from .standards import SIGMA_CT
        a.used.add("sigma_ct_allow")
        return SIGMA_CT[max(g for g in SIGMA_CT if g <= max(20.0, min(a.v("fck"), 40.0)))]
    return a.v("sigma_ct_allow")


def c_anchor(case: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        n = int(a.v("n_anchors"))
        D = a.v("D")
        if case == "seismic":
            M, W = Mrw(a).value, shell_roof_kN(a) * (1.0 - 0.4 * a.v("Av"))
        else:
            mw = wind_action(a, "moment")
            M, W = mw.value, shell_roof_kN(a)
        Upress = a.v("design_pressure") * math.pi * D ** 2 / 4.0
        step = an.max_anchor_tension(M, n, D, W - Upress)
        pre = [mw] if case == "wind" else []
        return _chk(f"ANCH-{case.upper()}", f"Peak anchor tension, {case}{' (tank empty)' if case == 'wind' else ''}",
                    step.value, anchor_allow(a), "<=", "kN", C.API650_E_ANCH, case.capitalize(), pre + [step],
                    ["Increase number of anchors", "Increase bolt diameter / grade",
                     "Increase bolt circle"] if step.value > anchor_allow(a) else [])
    return fn


def c_wind_slide(a: Acc) -> CheckResult:
    return _sliding_with_anchors(a, _wind_friction(a), "wind")


def _wind_friction(a: Acc) -> CheckResult:
    V = wind_action(a, "shear")
    N = shell_roof_kN(a) + Wf(a) - a.v("design_pressure") * math.pi * a.v("D") ** 2 / 4.0
    r = stab.sliding(V.value, max(N, 0.0), a.v("mu"), a.v("fs_wind_sliding"), "Wind (tank empty)")
    r.check_id, r.name = "WIND-SLIDE", "Wind sliding, tank empty"
    r.steps = [V, CalcStep("Normal force, empty tank", "N", "Ws + Wr + Wf - p pi D^2/4",
                           f"{shell_roof_kN(a):.1f} + {Wf(a):.1f} - {a.v('design_pressure')} x pi x {a.v('D')}^2/4", N,
                           "kN", C.STATICS)] + r.steps
    if r.numeric_pass is False:
        r.corrective_actions = ["Anchor bolts designed for shear", "Shear keys / tank-to-ringwall restraint"]
    return r


def _ase(da_mm: float) -> float:
    """Tensile stress area of an ISO coarse-thread bolt (IS 4218 / ISO 898 pitch)."""
    pitch = {12: 1.75, 16: 2.0, 20: 2.5, 24: 3.0, 30: 3.5, 36: 4.0, 42: 4.5, 48: 5.0, 56: 5.5, 64: 6.0}.get(int(round(da_mm)))
    if pitch is None:
        raise ValueError(f"Bolt diameter {da_mm} mm is not a standard metric size")
    return math.pi / 4 * (da_mm - 0.9382 * pitch) ** 2


def anchor_shear(a: Acc, case: str) -> tuple[float, "aci.AnchorShear", list[CalcStep]]:
    """Factored shear on one anchor and its ACI 318 shear strengths. Half the anchors are taken as effective
    (those on the side the load comes from), and friction is ignored once anchors are relied on."""
    n = int(a.v("n_anchors"))
    if n <= 0:
        raise ValueError("No anchors")
    da = a.v("anchor_dia")
    Ase = _ase(da)
    rb = a.v("bolt_circle") / 2.0
    R = a.v("D") / 2.0
    hef = a.v("anchor_embedment") * 1000
    if method_of(a) in ("raft", "piled_raft"):
        from .methods import raft
        rf = raft(a)
        ca1 = (rf["Dr"] / 2 - rb) * 1000
        ha = rf["t"] * 1000
    else:
        t = a.v("wall_t")
        ca1 = min(rb - (R - t / 2), (R + t / 2) - rb) * 1000
        ha = (a.v("wall_h") + ringwall(a)["Dft"]) * 1000
    s_mm = math.pi * a.v("bolt_circle") * 1000 / n
    cracked = a.v("concrete_condition") == "cracked"
    capT = aci.capacity(hef, ca1 if method_of(a) not in ("raft", "piled_raft") else 10 * hef, ca1, s_mm, a.v("fck"),
                        a.v("anchor_abrg"), cracked, False, 0.0, a.v("fy"))
    Ncb = capT.breakout / 0.70
    cap = aci.shear_capacity(da, Ase, a.v("anchor_fy"), a.v("anchor_fu"), hef, ca1, s_mm, ha, a.v("fck"), cracked, Ncb)
    if case == "wind":
        V = wind_action(a, "shear")
        lf, lf_note = (a.opt("lf_wind") or 1.5), "IS 456 Table 18: 1.5 on wind"
    else:
        V = base_shear(a)
        lf, lf_note = a.v("lf_anchor"), "API 650 Annex E forces to strength level"
    n_eff = n / 2.0
    Vua = lf * V.value / n_eff
    pre = [V, CalcStep("Factored shear per anchor", "Vua", "lf x V / (n/2)  (half the anchors effective, no friction)",
                       f"{lf:.2f} x {V.value:.1f} / ({n}/2)", Vua, "kN", C.ACI_17_GEN, note=lf_note),
           CalcStep("Edge distance in the direction of shear", "ca1", "nearest free face of the concrete",
                    f"{ca1:.0f}", ca1, "mm", C.GEOMETRY),
           CalcStep("Bolt tensile stress area", "Ase", "pi/4 (d - 0.9382 p)^2", f"M{da:.0f}", Ase, "mm2", C.ACI_17_STEEL)]
    return Vua, cap, pre


def _anchor_shear_check(a: Acc, case: str, cid: str, name: str) -> CheckResult:
    Vua, cap, pre = anchor_shear(a, case)
    caps = {"steel": cap.steel / 1000, "concrete breakout": cap.breakout / 1000, "pryout": cap.pryout / 1000}
    gov = min(caps, key=caps.get)
    r = _chk(cid, name, Vua, caps[gov], "<=", "kN", C.ACI_17_VB if gov == "concrete breakout" else
             C.ACI_17_PRY if gov == "pryout" else C.ACI_17_STEEL, case.capitalize(), pre + cap.steps,
             (["More anchors (shear shared by more bolts)", "Thicker ringwall / bolts further from the edge "
               "(more breakout strength)", "Shear key or edge reinforcement (hairpins) around the anchors"]
              if Vua > caps[gov] else []))
    r.steps.append(CalcStep("Governing shear strength", "phi Vn", "min(phi Vsa, phi Vcb, phi Vcp)", f"{gov} governs",
                            caps[gov], "kN", C.ACI_17_GEN))
    return r


def _friction_ok(a: Acc, case: str) -> bool:
    return bool((_wind_friction if case == "wind" else _seis_friction)(a).numeric_pass)


def c_anchor_shear(a: Acc) -> CheckResult:
    worst = None
    for case in ("wind", "seismic"):
        if _friction_ok(a, case):
            continue
        r = _anchor_shear_check(a, case, "ANCH-SHEAR", "Anchor bolt shear (ACI 318)")
        if worst is None or (r.utilisation or 0) > (worst.utilisation or 0):
            worst = r
    if worst is None:
        Vua, cap, pre = anchor_shear(a, "wind")
        phiVn = min(cap.steel, cap.breakout, cap.pryout) / 1000
        return _chk("ANCH-SHEAR", "Anchor bolt shear (ACI 318): friction carries the lateral loads", 0.0, phiVn, "<=",
                    "kN", C.ACI_17_GEN, "Wind / seismic",
                    [CalcStep("Anchor shear demand", "Vua", "friction resists wind and seismic sliding with the "
                              "required margin, so the anchors take no shear", "0 (see WIND-SLIDE / SEIS-SLIDE)", 0.0,
                              "kN", C.API650_E_SLIDE)]
                    + cap.steps, [])
    worst.name = f"Anchor bolt shear (ACI 318), {worst.load_case.lower()}"
    return worst


def c_anchor_interaction(a: Acc) -> CheckResult:
    worst = None
    for case in ("seismic", "wind"):
        Nua, capT, _ = anchor_concrete(a, case)
        Vua, capV, _ = anchor_shear(a, case)
        if _friction_ok(a, case):
            Vua = 0.0                               # friction takes the shear in this case
        phiNn = min(max(capT.breakout, capT.reinforcement), capT.pullout, capT.blowout, capV.steel_tension) / 1000
        phiVn = min(capV.steel, capV.breakout, capV.pryout) / 1000
        rn, rv = Nua / phiNn, Vua / phiVn
        if rv <= 0.2 or rn <= 0.2:
            val, rule = max(rn, rv), "one ratio <= 0.2: full strength in the other direction (17.8.1/17.8.2)"
            lim = 1.0
        else:
            val, rule, lim = rn + rv, "Nua/phiNn + Vua/phiVn <= 1.2 (17.8.3)", 1.2
        steps = [CalcStep("Tension ratio", "Nua/phiNn", "factored tension / governing tension strength",
                          f"{Nua:.1f} / {phiNn:.1f}", rn, "-", C.ACI_17_INT),
                 CalcStep("Shear ratio", "Vua/phiVn", "factored shear / governing shear strength",
                          f"{Vua:.1f} / {phiVn:.1f}", rv, "-", C.ACI_17_INT),
                 CalcStep("Interaction", "I", rule, f"max({rn:.3f}, {rv:.3f})" if lim == 1.0 else f"{rn:.3f} + {rv:.3f}",
                          val, "-", C.ACI_17_INT)]
        r = _chk("ANCH-INT", "Anchor tension + shear interaction (ACI 318)", val, lim, "<=", "-", C.ACI_17_INT,
                 case.capitalize(), steps, ["More anchors", "Deeper embedment / anchor reinforcement",
                                            "Shear key to take the shear off the anchors"] if val > lim else [])
        if worst is None or (r.utilisation or 0) > (worst.utilisation or 0):
            worst = r
    return worst


def _sliding_with_anchors(a: Acc, friction: CheckResult, case: str) -> CheckResult:
    """Friction first; when friction is not enough and the tank is anchored, the anchors must take the shear."""
    if friction.numeric_pass or not (a.opt("n_anchors") or 0) > 0:
        return friction
    try:
        r = _anchor_shear_check(a, case, friction.check_id, friction.name + ": friction not enough, anchors in shear")
    except Missing:
        return friction
    note = dataclasses.replace(friction.steps[-1], note=f"below the required {friction.capacity:g}: the anchors are "
                               "designed for the full shear, friction ignored")
    r.steps = friction.steps[:-1] + [note] + r.steps[1:]
    return r


def c_hoop(a: Acc) -> CheckResult:
    h = hoop(a)
    Tu = a.v("lf_static") * h["T"]
    req = rwm.hoop_steel_required(Tu, a.v("fy"))
    steps = h["steps"] + [CalcStep("Factored hoop tension", "Tu", "lf T", f"{a.v('lf_static')} x {h['T']:.0f}",
                                   Tu, "kN", C.IS456_LOADS), req, h["As"]]
    return _chk("RW-HOOP", "Ringwall hoop steel", req.value, h["As"].value, "<=", "mm2", C.IS456_TENSION, h["case"],
                steps, ["Increase number of hoop bars", "Increase hoop bar diameter"]
                if req.value > h["As"].value else [])


def c_tension(a: Acc) -> CheckResult:
    if a.v("rw_tension_basis") == "cracked (steel only)":
        return CheckResult("RW-TENSION", "Ringwall concrete direct tension", None, None, "<=", "MPa",
                           C.IS3370_TENSION, "-", missing_inputs=[
                               "not applicable: engineer selected a cracked-section hoop design (steel only); "
                               "crack width to be checked to the project specification"])
    h = hoop(a)
    st_ = rwm.direct_tension_stress(h["T"], a.v("wall_t"), a.v("wall_h"), h["As"].value, a.v("fck"))
    lim = sigma_ct_allow(a)
    return _chk("RW-TENSION", "Ringwall concrete direct tension (uncracked)", st_[1].value, lim,
                "<=", "MPa", C.IS3370_TENSION, h["case"], h["steps"] + [h["As"]] + st_,
                ["Increase ringwall thickness", "Add hoop steel (small effect)"]
                if st_[1].value > lim else [])


def c_vert(a: Acc) -> CheckResult:
    prov, mn = rwm.vertical_steel(a.v("vert_bar_dia"), a.v("vert_spacing"), a.v("wall_t"))
    return _chk("RW-VERT", "Ringwall minimum vertical steel", mn.value, prov.value, "<=", "mm2/m", C.IS456_WALL_MIN,
                "Detailing", [prov, mn], ["Reduce vertical bar spacing", "Increase vertical bar diameter"]
                if mn.value > prov.value else [])


def quantities(inp: DesignInput, errors: dict) -> dict:
    a = Acc(inp, errors)
    if inp.meta.method not in ("ringwall_strip", "ringwall"):
        from .methods import method_quantities
        return method_quantities(a)
    try:
        rw = ringwall(a)
        if rw["Dft"] == 0:
            q = qty.take_off(a.v("D"), rw["b"], 0.0, rw["t"], a.v("wall_h"), 0.0, rw["Df"], 0.0, a.v("pcc_t"),
                             a.v("pcc_offset"), a.v("work_space"), a.v("cover"), None, None,
                             (a.v("hoop_bar_dia"), a.v("hoop_bar_count")), (a.v("vert_bar_dia"), a.v("vert_spacing")),
                             a.v("lap_percent"))
            return {"lines": q.lines, "missing": [], "unverified_inputs": a.unverified}
        ftg_bar = (a.v("bar_dia"), a.v("spacing"))
        dist = (a.v("dist_bar_dia"), a.v("dist_spacing"))
        hoopb = (a.v("hoop_bar_dia"), a.v("hoop_bar_count"))
        vert = (a.v("vert_bar_dia"), a.v("vert_spacing"))
        q = qty.take_off(a.v("D"), rw["b"], rw["Dft"], rw["t"], a.v("wall_h"), rw["inner"], rw["Df"], rw["hs"],
                         a.v("pcc_t"), a.v("pcc_offset"), a.v("work_space"), a.v("cover"), ftg_bar, dist, hoopb,
                         vert, a.v("lap_percent"))
    except Missing as m:
        return {"lines": [], "missing": m.keys}
    except (ValueError, ArithmeticError, TypeError, KeyError) as e:
        return {"lines": [], "missing": [f"error: {e}"]}
    return {"lines": q.lines, "missing": [], "unverified_inputs": a.unverified}


def anchor_concrete(a: Acc, case: str) -> tuple[float, aci.AnchorConcrete, list[CalcStep]]:
    """Factored tension on the most-loaded anchor and its ACI 318 concrete capacities."""
    n = int(a.v("n_anchors"))
    D = a.v("D")
    rb = a.v("bolt_circle") / 2.0
    R = D / 2.0
    hef = a.v("anchor_embedment") * 1000
    if method_of(a) in ("raft", "piled_raft"):
        from .methods import raft
        rf = raft(a)
        ca_out = (rf["Dr"] / 2 - rb) * 1000
        ca_in = 10.0 * hef          # continuous slab inward: no edge on that side
        if ca_out <= 0:
            raise ValueError(f"Bolt circle radius {rb:.3f} m is outside the raft (radius {rf['Dr'] / 2:.3f} m)")
        depth = rf["t"] * 1000 - a.v("cover")
        if hef > depth:
            raise ValueError(f"Embedment {hef:.0f} mm exceeds raft thickness less cover ({depth:.0f} mm)")
        per_face, As_r, bars_note = 0, 0.0, "none assumed in a raft (plain-concrete breakout governs)"
    else:
        t = a.v("wall_t")
        ca_in, ca_out = (rb - (R - t / 2)) * 1000, ((R + t / 2) - rb) * 1000
        if min(ca_in, ca_out) <= 0:
            raise ValueError(f"Bolt circle radius {rb:.3f} m is not inside the ringwall (faces at {R - t / 2:.3f} and "
                             f"{R + t / 2:.3f} m). Move the bolt circle or the wall.")
        depth = (a.v("wall_h") + ringwall(a)["Dft"]) * 1000 - a.v("cover")
        if hef > depth:
            raise ValueError(f"Embedment {hef:.0f} mm exceeds ringwall + footing depth less cover ({depth:.0f} mm)")
        sv = a.v("vert_spacing")
        per_face = 2 * math.floor(0.5 * hef / sv) + 1
        As_r = 2 * per_face * math.pi * a.v("vert_bar_dia") ** 2 / 4
        bars_note = f"2 x {per_face} x pi x {a.v('vert_bar_dia')}^2/4"
    s_mm = math.pi * a.v("bolt_circle") * 1000 / n
    tb = c_anchor(case)(a).demand
    Nua = a.v("lf_anchor") * tb
    cap = aci.capacity(hef, ca_in, ca_out, s_mm, a.v("fck"), a.v("anchor_abrg"),
                       a.v("concrete_condition") == "cracked", case == "seismic", As_r, a.v("fy"))
    pre = [CalcStep("Factored anchor tension", "Nua", "lf x peak anchor tension", f"{a.v('lf_anchor')} x {tb:.4g}",
                    Nua, "kN", C.STATICS),
           CalcStep("Edge distances", "ca", "bolt circle vs wall faces", f"inner {ca_in:.0f} mm, outer {ca_out:.0f} mm",
                    min(ca_in, ca_out), "mm", C.STATICS),
           CalcStep("Anchor reinforcement near anchor", "As,ar", "2 faces x (2 floor(0.5 hef/s) + 1) bars",
                    bars_note, As_r, "mm2", C.ACI_17_REINF)]
    return Nua, cap, pre


def c_anchor_concrete(kind: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        worst: Optional[CheckResult] = None
        for case in ("seismic", "wind"):
            try:
                Nua, cap, pre = anchor_concrete(a, case)
            except Missing:
                if case == "wind":
                    continue
                raise
            if kind == "breakout":
                capN = max(cap.breakout, cap.reinforcement) / 1000
                note = ("anchor reinforcement governs (17.5.2.1)" if cap.reinforcement > cap.breakout
                        else "plain concrete breakout governs")
                r = _chk("ANCH-CONC", "Anchor concrete breakout / anchor reinforcement (ACI 318)", Nua, capN, "<=",
                         "kN", C.ACI_17_NB, case.capitalize(), pre + cap.steps,
                         ["Add vertical bars next to each anchor (anchor reinforcement)", "Increase embedment",
                          "Thicken the ringwall (more edge distance)"] if Nua > capN else [])
                r.steps.append(CalcStep("Governing resistance", "phi Nn", "max(phi Ncb, 0.75 As fy)", note, capN, "kN",
                                        C.ACI_17_REINF))
            else:
                capN = min(cap.pullout, cap.blowout) / 1000
                r = _chk("ANCH-PULL", "Anchor pull-out / side-face blowout (ACI 318)", Nua, capN, "<=", "kN",
                         C.ACI_17_PULL, case.capitalize(), pre + cap.steps,
                         ["Larger anchor plate / washer (Abrg)", "Thicken the ringwall"] if Nua > capN else [])
            if worst is None or (r.utilisation or 0) > (worst.utilisation or 0):
                worst = r
        assert worst is not None
        return worst
    return fn


def c_overturning(a: Acc) -> CheckResult:
    rw = ringwall(a)
    Wfd = ring_total(a, rw, {"ringwall", "footing"}, buoyant=True)
    Wg = ring_total(a, rw, {"soil (inner)", "soil (outer)"}, buoyant=True)
    r = stab.overturning_anchored(a.v("D"), Wp(a), Wf(a), shell_roof_kN(a), Wfd, Wg, Ms(a).value,
                                  a.v("fs_overturning"))
    r.steps = [Ms(a)] + r.steps
    return r


def c_uplift(a: Acc) -> CheckResult:
    us = uplift(a)
    U = us.value
    rw = ringwall(a)
    R = ring_total(a, rw, buoyant=True)
    if U <= 0:                                   # atmospheric tank: nothing lifts the foundation
        return CheckResult("UPL-GLOBAL", "Global uplift (no design uplift)", 0.0, R, "<=", "kN", C.STATICS,
                           "Empty tank / uplift", steps=[us])
    r = stab.global_uplift(U, R, a.v("fs_uplift"), "Design uplift vs foundation weight (buoyant where below GWT)")
    r.steps.insert(0, us)
    if r.numeric_pass is False:
        r.corrective_actions = ["Increase footing width or thickness", "Increase soil cover over footing"]
    return r


def c_settle(which: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        s = settlement(a)
        Wt = settle_tank_load(a)
        given = a.opt("settle_load") is not None
        nlay = sum(1 for r in a.table("soil_layers")
                   if str(r.get("compressible", "0")).strip().lower() in ("1", "true", "yes", "y"))
        steps = [CalcStep("Tank load for settlement (sustained)", "W", "input" if given else "operating_t x g",
                          f"{Wt:.0f}" if given else f"{a.v('operating_t')} x 9.81", Wt, "kN", C.VENDOR,
                          note="" if given else "vendor operating weight (no settlement load given)"),
                 CalcStep(f"Net pressure under the {s['where']}", "q_net", "q_gross - gamma Df",
                          f"{s['q_pad']:.1f} - {a.v('gamma_soil')} x {s['Df_load']} (loaded diameter {s['D_load']:.2f} m)",
                          s["q_net"], "kPa", C.STATICS),
                 CalcStep("Immediate settlement (centre)", "Si,c", "elastic, flexible circle", s["imm_method"],
                          s["imm_c"], "mm", C.IS8009_IMM),
                 CalcStep("Immediate settlement (edge)", "Si,e", "(2/pi) Si,c", f"2/pi x {s['imm_c']:.2f}", s["imm_e"],
                          "mm", C.IS8009_IMM),
                 CalcStep("Consolidation (centre)", "Sc,c", "sum Cc h/(1+e0) log10((sigma0' + d_sigma)/sigma0'), Boussinesq",
                          f"{nlay} compressible layer(s) in 0.5 m sublayers; q_net {s['q_net']:.1f} kPa, D {s['D_load']:.2f} m, "
                          f"founding depth {s['Df_load']} m, water table {a.v('gwt_depth')} m (sigma0' includes the soil "
                          "above founding level)", s["cons_c"], "mm", C.IS8009_CONS),
                 CalcStep("Consolidation (edge)", "Sc,e", "same at r = R", "same sublayers, stress at the edge (r = R)",
                          s["cons_e"], "mm", C.IS8009_CONS)]
        tag = ["settlement method: estimate pending geotech acceptance"]
        acts = ["Ground improvement (stone columns, DSM)", "Preloading / surcharge with wick drains",
                "Piled raft or piled ringwall"]
        if which == "centre":
            d, lim, nm = s["centre"], a.v("limit_centre"), "Total settlement, centre"
        elif which == "edge":
            d, lim, nm = s["edge"], a.v("limit_edge"), "Total settlement, edge"
        else:
            d, lim, nm = s["centre"] - s["edge"], a.v("limit_diff"), "Centre-to-edge differential settlement"
        return _chk(f"SET-{which.upper()}", nm, d, lim, "<=", "mm", C.PROJECT_SPEC, "Operating (long term)",
                    steps, acts if d > lim else [], tag)
    return fn


NOT_IMPLEMENTED: list[tuple[str, str, str]] = []


def anchor_plan(inp: DesignInput) -> list[tuple[str, str, Callable[[Acc], CheckResult]]]:
    n = None
    fv = inp.values.get("n_anchors")
    if fv is not None and fv.value not in (None, ""):
        try:
            n = int(float(fv.value))
        except ValueError:
            n = None
    if n == 0:
        return [("ANCH-J", "Anchorage ratio J (unanchored)", c_j)]
    return [("ANCH-SEISMIC", "Peak anchor tension, seismic", c_anchor("seismic")),
            ("ANCH-WIND", "Peak anchor tension, wind (empty)", c_anchor("wind")),
            ("ANCH-CONC", "Anchor concrete breakout (ACI 318)", c_anchor_concrete("breakout")),
            ("ANCH-PULL", "Anchor pull-out / blowout (ACI 318)", c_anchor_concrete("pullout")),
            ("ANCH-SHEAR", "Anchor bolt shear (ACI 318)", c_anchor_shear),
            ("ANCH-INT", "Anchor tension + shear interaction (ACI 318)", c_anchor_interaction),
            ("ANCH-SPACE", "Anchor spacing (API 650)", c_anchor_spacing)]


def c_anchor_spacing(a: Acc) -> CheckResult:
    """API 650 5.12.3: anchors not more than 3 m apart round the bolt circle."""
    n, bcd = a.v("n_anchors"), a.v("bolt_circle")
    s = math.pi * bcd / n
    st = CalcStep("Anchor spacing on the bolt circle", "s", "pi BCD / n", f"pi x {bcd:g} / {n:g}", s, "m",
                  C.API650_ANCH_SPACING)
    return _chk("ANCH-SPACE", "Anchor spacing (API 650)", s, 3.0, "<=", "m", C.API650_ANCH_SPACING, "Geometry", [st],
                [f"At least {math.ceil(math.pi * bcd / 3.0)} anchors are needed on a {bcd:g} m bolt circle; the "
                 f"{n:g}-bolt standard does not meet the 3 m limit for this diameter"] if s > 3.0 + 1e-9 else [])


def check_plan(inp: DesignInput) -> list[tuple[str, str, Callable[[Acc], CheckResult]]]:
    if inp.meta.method != "ringwall_strip":
        from .methods import plan_for
        return plan_for(inp)
    n = None
    fv = inp.values.get("n_anchors")
    if fv is not None and fv.value not in (None, ""):
        try:
            n = int(float(fv.value))
        except ValueError:
            n = None
    from .cal003 import plan as cal003_plan
    return cal003_plan(inp)


def extended_plan(n: Optional[int]) -> list[tuple[str, str, Callable[[Acc], CheckResult]]]:
    """The earlier, wider ringwall check set (ACI anchors, IS 3370 tension, ring bending, ...). Not used: the
    ringwall with footing is checked exactly as the issued calculation CAL-003 does (cal003.py)."""
    plan = [
        ("BRG-SBC-SUPPORT", "Design SBC supported by IS 6403", c_sbc_support),
        ("BRG-RW-OPERATING", "Ringwall footing bearing, operating", c_bearing_strip("operating", None)),
        ("BRG-RW-HYDROTEST", "Ringwall footing bearing, hydrotest", c_bearing_strip("hydrotest", "hydro_bearing_increase")),
        ("BRG-RW-SEISMIC", "Ringwall footing bearing, seismic", c_bearing_strip("seismic", "seismic_bearing_increase")),
        ("BRG-PAD-OPERATING", "Tank pad bearing, operating", c_pad("operating")),
        ("BRG-PAD-HYDROTEST", "Tank pad bearing, hydrotest", c_pad("hydrotest")),
        ("FTG-FLEX", "Footing bottom steel", c_footing("flex")),
        ("FTG-SHEAR", "Footing one-way shear", c_footing("shear")),
        ("SEIS-SLIDE", "Seismic sliding", c_slide),
        ("WIND-SLIDE", "Wind sliding, tank empty", c_wind_slide),
        ("RW-HOOP", "Ringwall hoop steel", c_hoop),
        ("RW-RING", "Ring bending from strip eccentricity", c_ring_bending),
        ("RW-TENSION", "Ringwall concrete direct tension", c_tension),
        ("RW-VERT", "Ringwall minimum vertical steel", c_vert),
        ("OVT-ANCH", "Overturning stability (E.6.2.3)", c_overturning),
        ("UPL-GLOBAL", "Global uplift", c_uplift),
        ("SET-CENTRE", "Total settlement, centre", c_settle("centre")),
        ("SET-EDGE", "Total settlement, edge", c_settle("edge")),
        ("SET-DIFF", "Differential settlement", c_settle("diff")),
    ]
    if n == 0:
        plan.insert(8, ("ANCH-J", "Anchorage ratio J (unanchored)", c_j))
    else:
        plan.insert(8, ("ANCH-SEISMIC", "Peak anchor tension, seismic", c_anchor("seismic")))
        plan.insert(9, ("ANCH-WIND", "Peak anchor tension, wind (empty)", c_anchor("wind")))
        plan.insert(10, ("ANCH-CONC", "Anchor concrete breakout (ACI 318)", c_anchor_concrete("breakout")))
        plan.insert(11, ("ANCH-PULL", "Anchor pull-out / blowout (ACI 318)", c_anchor_concrete("pullout")))
        plan.insert(12, ("ANCH-SHEAR", "Anchor bolt shear (ACI 318)", c_anchor_shear))
        plan.insert(13, ("ANCH-INT", "Anchor tension + shear interaction (ACI 318)", c_anchor_interaction))
        plan.insert(14, ("ANCH-SPACE", "Anchor spacing (API 650)", c_anchor_spacing))
    return plan


def _run_one(inp: DesignInput, errors: dict, cid: str, name: str, fn) -> CheckResult:
    a = Acc(inp, errors)
    try:
        r = fn(a)
    except Missing as m:
        missing = sorted(set(m.keys) | {k for k in a.used if k in errors})
        return CheckResult(cid, name, None, None, "<=", "", None, "-",
                           missing_inputs=[f"{k}{' (' + errors[k] + ')' if k in errors else ''}" for k in missing])
    except (ValueError, ArithmeticError, TypeError, KeyError) as e:
        return CheckResult(cid, name, None, None, "<=", "", None, "-", missing_inputs=[f"error: {e}"])
    unv = sorted(set(r.unverified_inputs) | set(a.unverified))
    return dataclasses.replace(r, unverified_inputs=unv)


def derived_values(inp: DesignInput, errors: dict) -> list[dict]:
    items: list[tuple[str, Callable[[Acc], Any]]] = [
        ("Ws", lambda a: shell(a).steps[0]), ("Xs", lambda a: shell(a).steps[1]),
        ("Wf", lambda a: wts.bottom_plate_weight(a.v("bottom_plate_dia"), a.v("bottom_plate_t"), a.v("steel_gamma"))),
        ("gamma_L", lambda a: CalcStep("Liquid unit weight", "gamma_L", "rho g / 1000", f"{a.v('rho')} x 9.81 / 1000",
                                       gammaL(a), "kN/m3", C.STATICS)),
        ("Wp", lambda a: wts.product_weight(a.v("D"), a.v("HL"), gammaL(a))),
        ("masses", lambda a: masses(a).steps),
        ("Ti", lambda a: sei.impulsive_period(a.v("Ci"), a.v("HL"), a.v("D"),
                                              float(a.table("shell_courses")[0]["thickness_mm"]), a.v("rho"), a.v("E_steel"))),
        ("Tc", lambda a: sei.convective_period(a.v("D"), a.v("HL"))),
        ("Mrw", Mrw), ("Ms", Ms), ("V", base_shear),
        ("J", lambda a: J(a).steps),
        ("wind", wind_calc),
        ("hoop", lambda a: rwm.hoop_tension(a.v("K_lateral"), gammaL(a) * a.v("HL"), a.v("gamma_soil"),
                                            a.v("wall_h"), a.v("D"))),
    ]
    out = []
    for key, fn in items:
        a = Acc(inp, errors)
        try:
            res = fn(a)
        except (Missing, ValueError, ArithmeticError, TypeError, KeyError):
            continue
        for s in (res if isinstance(res, list) else [res]):
            out.append({"symbol": s.symbol, "name": s.name, "value": s.value, "unit": s.unit, "formula": s.formula,
                        "substitution": s.substitution, "note": s.note,
                        "clause": s.clause.to_dict() if s.clause else None,
                        "unverified_inputs": a.unverified})
    return out


def warnings_for(inp: DesignInput, errors: dict) -> list[str]:
    w = []
    a = Acc(inp, errors)
    try:
        comp = shell_roof_kN(a) + Wf(a)
        vend = Units.tonne_to_kN(a.v("empty_t"))
        if abs(comp - vend) / vend > 0.10:
            w.append(f"Computed empty weight {comp:.0f} kN differs from vendor {vend:.0f} kN by "
                     f"{100 * (comp - vend) / vend:+.0f}%. Reconcile shell/roof data with the vendor.")
    except (Missing, ValueError, ArithmeticError):
        pass
    try:
        op = Units.tonne_to_kN(a.v("operating_t"))
        est = shell_roof_kN(a) + Wf(a) + Wp(a)
        if abs(est - op) / op > 0.05:
            w.append(f"Vendor operating weight {op:.0f} kN vs empty + product at HL {est:.0f} kN "
                     f"({100 * (op - est) / est:+.1f}%). Check design density and liquid height.")
    except (Missing, ValueError, ArithmeticError):
        pass
    try:
        mm, sh = masses(a), shell(a)
        m = sei.ringwall_moment(a.v("Ai"), a.v("Ac"), mm.Wi, mm.Xi, sh.total_weight_kN, sh.cg_m, a.v("roof_weight"),
                                a.v("roof_cg"), mm.Wc, mm.Xc).value
        mv = a.v("seismic_moment_vendor")
        if mv > 0 and abs(m - mv) / mv > 0.10:
            w.append(f"Computed Mrw {m:.0f} kNm vs vendor seismic moment {mv:.0f} kNm (ratio {m / mv:.2f}). "
                     "Reconcile with the mechanical vendor; the engine uses the higher of the two.")
    except (Missing, ValueError, ArithmeticError):
        pass
    try:
        mv = a.v("wind_moment")
        mc = wind_calc(a)[4].value
        if mv > 0 and abs(mc - mv) / mv > 0.10:
            w.append(f"Vendor wind moment {mv:.0f} kNm vs IS 875-3 estimate {mc:.0f} kNm (ratio {mc / mv:.2f}). "
                     "The higher of the two is used; confirm the basis.")
    except (Missing, ValueError, ArithmeticError):
        pass
    try:
        if inp.meta.method not in ("ringwall_strip", "ringwall"):
            raise ValueError("no strip")
        qmax, qmin, _, _ = strip_pressure(a, "seismic")
        if qmin == 0:
            w.append("Seismic case: footing / ringwall in partial contact (e > b/6).")
    except (Missing, ValueError, ArithmeticError):
        pass
    return w


GEOM_SRC = "From the geometry"


def _num_v(v: dict, k: str) -> Optional[float]:
    f = v.get(k)
    try:
        return None if f is None or f.value in (None, "") else float(f.value)
    except (TypeError, ValueError):
        return None


def _heights(inp: DesignInput) -> DesignInput:
    """Wall height above and below ground. Entered by the user, they set the wall height (above + below) and the
    founding depth (below, plus the footing thickness when there is a footing). Otherwise they are shown from the
    wall height and the founding depth."""
    m = inp.meta.method
    if m not in ("ringwall_strip",) + WALL_ONLY:
        return inp
    footing = m == "ringwall_strip"
    v = dict(inp.values)
    if not v:
        return inp
    FV = type(next(iter(v.values())))
    ab, be = _num_v(v, "wall_h_above"), _num_v(v, "wall_h_below")
    Dft = _num_v(v, "footing_D") if footing else 0.0
    if Dft is None:
        return inp
    given = lambda k: v.get(k) is not None and not str(v[k].source or "").startswith(GEOM_SRC)
    if ab is not None and be is not None and given("wall_h_above") and given("wall_h_below"):
        src = "From the heights above and below ground"
        for k, val, txt in (("wall_h", ab + be, f"{ab:g} + {be:g}"),
                            ("Df", be + Dft, f"{be:g} + footing {Dft:g}" if footing else f"{be:g}")):
            if _num_v(v, k) is None or abs(_num_v(v, k) - val) > 1e-9:
                base = v[k].model_dump() if v.get(k) is not None else {}
                base.update({"value": round(val, 4), "source": f"{src}: {txt}"})
                v[k] = FV(**base)
        return inp.model_copy(update={"values": v})
    hw, Df = _num_v(v, "wall_h"), _num_v(v, "Df")
    if hw is None or Df is None:
        return inp
    below = round(max(Df - Dft, 0.0), 4) if footing else round(min(Df, hw), 4)
    for k, val, why in (("wall_h_below", below, "founding depth minus footing thickness" if footing
                         else "founding depth of the wall"),
                        ("wall_h_above", round(hw - below, 4), "wall height minus the depth below ground")):
        if _num_v(v, k) is None or abs(_num_v(v, k) - val) > 1e-9:
            base = v[k].model_dump() if v.get(k) is not None else {}
            base.update({"value": val, "source": f"{GEOM_SRC}: {why}"})
            v[k] = FV(**base)
    return inp.model_copy(update={"values": v})


def with_derived(inp: DesignInput) -> DesignInput:
    """Copy of the input whose derived values show what the checks use (for reports and the app): the soil over the
    outer footing projection is the founding depth minus the footing thickness."""
    inp = _heights(inp)
    v = inp.values
    if inp.meta.method in ("ringwall_strip",) and all(v.get(k) is not None and v[k].value not in (None, "")
                                                       for k in ("Df", "footing_D")):
        try:
            hs = round(max(float(v["Df"].value) - float(v["footing_D"].value), 0.0), 3)
        except (TypeError, ValueError):
            return inp
        cur = v.get("soil_over_footing")
        if cur is None or cur.value in (None, "") or abs(float(cur.value) - hs) > 1e-9:
            nv = dict(v)
            base = cur.model_dump() if cur is not None else {}
            base.update({"value": hs, "source": "From the geometry: founding depth minus footing thickness"})
            nv["soil_over_footing"] = type(next(iter(v.values())))(**base)
            return inp.model_copy(update={"values": nv})
    return inp


def run_design(inp: DesignInput, explain: bool = True) -> dict:
    inp = with_derived(inp)
    method = next((m for m in METHODS if m.key == inp.meta.method), None)
    errors = validate_inputs(inp)
    result: dict[str, Any] = {"meta": inp.meta.model_dump(), "input_errors": errors, "checks": [],
                              "derived": [], "warnings": [], "method_supported": bool(method and method.supported)}
    if method is None or not method.supported:
        result["checks"] = [CheckResult("METHOD", f"Method '{inp.meta.method}' has no automatic checks yet",
                                        None, None, "<=", "", None, "-",
                                        missing_inputs=[method.note if method else "unknown method"]).to_dict()]
        result["summary"] = _summary([])
        return result
    checks = [_run_one(inp, errors, cid, name, fn) for cid, name, fn in check_plan(inp) + _site_plan(inp)]
    checks += [CheckResult(cid, name, None, None, "<=", "", None, "-",
                           missing_inputs=[f"module not implemented yet ({ph})"]) for cid, name, ph in NOT_IMPLEMENTED]
    result["checks_obj"] = checks
    result["checks"] = [c.to_dict() for c in checks]
    result["derived"] = derived_values(inp, errors)
    result["quantities"] = quantities(inp, errors)
    result["warnings"] = warnings_for(inp, errors)
    result["summary"] = _summary(checks[:len(checks) - len(NOT_IMPLEMENTED)])
    result["summary"]["not_implemented"] = len(NOT_IMPLEMENTED)
    if explain:
        from .explain import explain_check
        for cd, c in zip(result["checks"], checks):
            cd["explanation"] = explain_check(c)
    result.pop("checks_obj")
    from .explain import SCOPE
    result["screening"] = screening(inp)
    result["scope"] = SCOPE
    from .readiness import readiness
    result["readiness"] = readiness(inp, result["checks"])
    return result


# ------------------------------------------------------------------ site screening
def _soil_words(inp: DesignInput) -> str:
    fv = inp.values.get("soil_type")
    words = [str(fv.value) if fv and fv.value else ""]
    words += [str(r.get("name") or "") for r in (inp.soil_layers.rows or [])]
    return " ".join(words).lower()


def screening(inp: DesignInput) -> list[dict]:
    """Site hazards that the foundation checks do not cover by themselves: liquefaction and clay consolidation.
    Each item says whether further work is needed and why."""
    def val(k):
        fv = inp.values.get(k)
        return None if fv is None or fv.value in (None, "") else fv.value
    out = []
    words = _soil_words(inp)
    zone = val("seismic_zone")
    gwt = val("gwt_depth")
    known = any(w in words for w in ("clay", "sand", "silt", "gravel", "rock"))
    sandy = any(w in words for w in ("sand", "silt")) or not known
    wet = gwt is not None and float(gwt) < 10.0
    if zone is None:
        out.append({"id": "SITE-LIQ", "item": "Liquefaction", "needed": True,
                    "reason": "Seismic zone not given: liquefaction cannot be screened (IS 1893 (Part 1) 6.3.4)."})
    elif zone in ("III", "IV", "V") and sandy and wet:
        out.append({"id": "SITE-LIQ", "item": "Liquefaction", "needed": True,
                    "reason": f"Zone {zone} with {'sandy or silty soil' if any(w in words for w in ('sand', 'silt')) else 'soil type not stated'} below "
                              f"the water table ({float(gwt):.1f} m down): evaluate liquefaction to IS 1893 (Part 1) Annex F "
                              "from SPT N values and fines content of each sand layer."})
    else:
        why = (f"zone {zone} (low seismicity)" if zone == "II" else "no sand or silt layers" if not sandy
               else "groundwater deeper than 10 m")
        out.append({"id": "SITE-LIQ", "item": "Liquefaction", "needed": False, "reason": f"Not needed: {why}."})
    vb = inp.values.get("Vb")
    if vb is not None and "ESTIMATE" in (vb.source or ""):
        out.append({"id": "SITE-WIND", "item": "Basic wind speed", "needed": True,
                    "reason": f"The site is not in the IS 875-3 Annex A list, so {vb.value:g} m/s is an estimate from the "
                              "nearest listed towns. Read the zone on IS 875-3 Fig. 1 for the exact site and enter it."})
    clay = "clay" in words
    has_consol = any(str(r.get("compressible", "0")).strip().lower() in ("1", "true", "yes", "y")
                     and str(r.get("Cc") or "").strip() not in ("", "0") for r in (inp.soil_layers.rows or []))
    if clay and not has_consol:
        out.append({"id": "SITE-CONSOL", "item": "Clay consolidation settlement", "needed": True,
                    "reason": "Clay at the site but no consolidation data: long-term settlement can be much larger than "
                              "the elastic settlement checked. Get oedometer tests (IS 2720 Part 15: Cc, e0, "
                              "preconsolidation pressure) and enter the clay as a compressible layer (IS 8009 Part 1)."})
    elif clay:
        out.append({"id": "SITE-CONSOL", "item": "Clay consolidation settlement", "needed": False,
                    "reason": "Included: the compressible clay layers are in the settlement checks."})
    return out


def c_site(item_id: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        if item_id == "SITE-LIQ" and a.opt("liq_fs") is not None:
            req = a.opt("liq_fs_req") or 1.0
            return _chk("SITE-LIQ", "Liquefaction: lowest factor of safety from the site study (IS 1893 Annex F)",
                        a.v("liq_fs"), req, ">=", "-", C.IS1893_LIQ, "Site",
                        [CalcStep("Lowest factor of safety against liquefaction", "FS_liq", "CRR / CSR, from the study",
                                  "", a.v("liq_fs"), "-", C.IS1893_LIQ),
                         CalcStep("Required factor of safety", "FS_req", "study / project requirement", "", req, "-",
                                  C.IS1893_LIQ)],
                        ["Ground improvement to densify the liquefiable layers", "Piles through the liquefiable layers"]
                        if a.v("liq_fs") < req else [])
        it = next(x for x in screening(a.inp) if x["id"] == item_id)
        return CheckResult(item_id, it["item"] + " (site screening)", None, None, "<=", "-",
                           C.IS1893_LIQ if item_id == "SITE-LIQ" else C.IS875_VB if item_id == "SITE-WIND"
                           else C.IS8009_CONSOL, "Site",
                           missing_inputs=[it["reason"]])
    return fn


def _site_plan(inp: DesignInput) -> list:
    return [(x["id"], x["item"], c_site(x["id"])) for x in screening(inp) if x["needed"]]


def run_checks(inp: DesignInput, skip: tuple[str, ...] = ()) -> list[CheckResult]:
    """All checks of the plan; `skip` drops check ids by prefix (the optimiser skips ground checks
    such as settlement while it searches, and verifies the final design with every check)."""
    inp = _heights(inp)
    errors = validate_inputs(inp)
    return [_run_one(inp, errors, cid, name, fn) for cid, name, fn in check_plan(inp) + (_site_plan(inp) if inp.meta.method != "ringwall_strip" else [])
            if not (skip and cid.startswith(skip))]


def _summary(checks: list[CheckResult]) -> dict:
    counts = {s.value: 0 for s in Status}
    for c in checks:
        counts[c.status.value] += 1
    return {"counts": counts,
            "engineering_feasible": bool(checks) and all(c.status is Status.PASS for c in checks),
            "numerically_passing": bool(checks) and all(c.numeric_pass is True for c in checks
                                                        if c.status is not Status.NOT_CHECKED)
            and counts["NOT_CHECKED"] == 0,
            "note": "PASS / FAIL follow the numbers with the values entered."}
