"""Ringwall with footing: the checks of the issued calculation CAL-003, in its section order.

Only the checks that calculation makes are run, each with the method it states (P/A + M/Z on a 1 m strip,
IS 1904 factors of 1.5, PIP hoop steel, 0.7 sqrt(fck) tension, the A.9 combined pressure and settlement, the
proportional bearing method of 9.4). Arithmetic and formula slips in the issued sheet are corrected, and each
step says what was corrected. The issued values are not used; every number comes from the inputs.

Sections:  A.2 seismic sliding   A.3 wind overturning and sliding   A.5.2 ringwall soil pressure
           A.5.3 footing steel and shear   A.6 / A.7 ringwall hoop and wall steel   A.8 uplift
           A.9 tank pad, ringwall total pressure, settlement   9.4 bearing capacity   9.5 immediate settlement
"""
from __future__ import annotations

import math
from typing import Callable, Optional

from ..core import clauses as C
from ..core.result import CalcStep, CheckResult
from ..modules import footing as ftg
from ..modules import ringwall as rwm
from ..modules import seismic as sei
from ..modules import weights as wts
from . import run as R
from .run import Acc, Missing, _chk

G = 9.81
GW = R.GW


def _s(label, sym, formula, sub, value, unit, clause=C.STATICS, note=""):
    return CalcStep(label, sym, formula, sub, value, unit, clause, note=note)


def _opt(a: Acc, key: str) -> Optional[float]:
    """An optional input: None when it is not given. A value given but rejected (input error) is not replaced
    by a default: the check is then NOT_CHECKED, naming the input."""
    if key in a.errors:
        raise Missing([key])
    return a.opt(key)


def _fos(a: Acc) -> float:
    v = _opt(a, "fs_stability")
    return 1.5 if v is None else v


def _inc(a: Acc, key: str) -> float:
    v = _opt(a, key)
    return 1.0 if v is None else v


# ------------------------------------------------------------------ shared quantities
def tank(a: Acc) -> dict:
    """Tank steel weights (kN): shell uncorroded and corroded, roof, bottom plate."""
    rows = a.table("shell_courses")
    courses = [wts.ShellCourse(i + 1, float(r["height_m"]), float(r["thickness_mm"]), float(r.get("ca_mm") or 0.0))
               for i, r in enumerate(rows)]
    s = R.shell(a)
    sc = wts.shell_weights(a.v("D"), courses, a.v("steel_gamma"), corroded=True)
    return {"Ws": s.total_weight_kN, "Ws_c": sc.total_weight_kN, "Wr": a.v("roof_weight"), "Wf": R.Wf(a),
            "Xs": s.cg_m}


def Ah(a: Acc) -> tuple[float, CalcStep]:
    v = _opt(a, "Ah")
    if v is not None:
        return v, _s("Horizontal seismic coefficient", "Ah", "(Z/2)(I/R)(Sa/g)", "input", v, "-", C.IS1893_AH)
    av = a.v("Av")
    return 1.5 * av, _s("Horizontal seismic coefficient", "Ah", "1.5 Av (IS 1893: Av = 2/3 Ah)",
                        f"1.5 x {av}", 1.5 * av, "-", C.IS1893_AH)


def wind(a: Acc) -> dict:
    """A.3.1: Fz = Cf Ae pz to IS 875-3; the higher of this and the vendor values is used."""
    steps = R.wind_calc(a)
    Fz, Mz = steps[3].value, steps[4].value
    vs, vm = _opt(a, "wind_shear"), _opt(a, "wind_moment")
    Fw = max(Fz, vs or 0.0)
    Mw = max(Mz, vm or 0.0)
    steps += [_s("Wind shear used (higher of IS 875 and vendor)", "Fw", "max(Fz, vendor)",
                 f"max({Fz:.1f}, {vs if vs is not None else '-'})", Fw, "kN"),
              _s("Wind moment used (higher of IS 875 and vendor)", "Mw", "max(Fz H/2, vendor)",
                 f"max({Mz:.1f}, {vm if vm is not None else '-'})", Mw, "kNm")]
    return {"Fw": Fw, "Mw": Mw, "steps": steps}


def geometry(a: Acc) -> dict:
    rw = R.ringwall(a)
    D, t, b, inner = a.v("D"), rw["t"], rw["b"], rw["inner"]
    d_in = D - 2.0 * (inner + t / 2.0)
    d_out = D + 2.0 * (b - inner - t / 2.0)
    At = math.pi * D ** 2 / 4.0
    Af = math.pi / 4.0 * (d_out ** 2 - d_in ** 2)
    return {"rw": rw, "D": D, "t": t, "b": b, "inner": inner, "outer": rw["outer"], "d_in": d_in, "d_out": d_out,
            "At": At, "Af": Af, "hw": a.v("wall_h"), "Dft": rw["Dft"]}


def fdn_parts(a: Acc, g: dict, buoyant: bool) -> list[tuple[str, float]]:
    """Ringwall, footing and soil over both projections, each part split at ground level (kN, whole ring, at its own
    centroid diameter; buoyant below the water table when asked)."""
    D, xw = a.v("D"), g["rw"]["xw"]
    gwt = a.v("gwt_depth") if buoyant else None
    out = []
    for c in g["rw"]["comps"]:
        width = c.area / (c.zbot - c.ztop)
        for part, z0, z1 in (("above ground", c.ztop, min(c.zbot, 0.0)), ("below ground", max(c.ztop, 0.0), c.zbot)):
            if z1 - z0 <= 1e-9:
                continue
            piece = R.Comp(c.name, width * (z1 - z0), c.x, z0, z1, c.gamma)
            name = "tank pad fill (inner)" if c.name.startswith("soil (inner)") and part == "above ground" else c.name
            out.append((f"{name}, {part}", piece.weight(gwt, R.gw(a)) * math.pi * (D + 2.0 * (c.x - xw))))
    return out


def fdn_weight(a: Acc, g: dict, buoyant: bool) -> float:
    """Ringwall + footing + soil over both projections (kN), each at its own centroid diameter."""
    return sum(w for _, w in fdn_parts(a, g, buoyant))


def fdn_sub(a: Acc, g: dict, buoyant: bool) -> str:
    return " + ".join(f"{w:,.0f} ({n})" for n, w in fdn_parts(a, g, buoyant))


def wet(a: Acc) -> bool:
    """Water table at or above the founding level: buoyant weights below it."""
    return a.v("gwt_depth") < a.v("Df")


def line_load_factor(g: dict) -> tuple[float, float, list[CalcStep]]:
    """A.4: R = M / (pi beta^2 a^2), a = outer radius of the ringwall, beta = 2/3 (1 - alpha^3) / (1 - alpha^2)."""
    ao = g["D"] / 2.0 + g["t"] / 2.0
    ai = g["D"] / 2.0 - g["t"] / 2.0
    al = ai / ao
    beta = 2.0 / 3.0 * (1 - al ** 3) / (1 - al ** 2)
    den = math.pi * beta ** 2 * ao ** 2
    return den, beta, [_s("Ratio of radii", "alpha", "a_inner / a_outer", f"{ai:.3f} / {ao:.3f}", al, "-"),
                       _s("Radius ratio for the shell load", "beta", "2/3 (1 - alpha^3) / (1 - alpha^2)",
                          f"2/3 x (1 - {al:.4f}^3) / (1 - {al:.4f}^2)", beta, "-")]


# ------------------------------------------------------------------ A.5.2 ringwall strip (1 m length)
def strip(a: Acc) -> dict:
    """Loads per metre on the ringwall footing and the soil pressure for the three load cases."""
    g = geometry(a)
    D, t, b, hw, inner, Dft = g["D"], g["t"], g["b"], g["hw"], g["inner"], g["Dft"]
    rw = g["rw"]
    gc, gs = a.v("gamma_c"), a.v("gamma_soil")
    gL = R.gammaL(a)
    HL, Av = a.v("HL"), a.v("Av")
    steps: list[CalcStep] = []
    emp = _opt(a, "empty_t")
    if emp is not None:
        W1 = emp * G / (math.pi * D)
        steps.append(_s("Empty tank load per metre (vendor)", "W1", "W_empty g / (pi D)", f"{emp} x 9.81 / (pi x {D})",
                        W1, "kN/m"))
    else:
        W1 = R.shell_roof_kN(a) / (math.pi * D)
        steps.append(_s("Shell + roof load per metre", "W1", "(Ws + Wr) / (pi D)",
                        f"{R.shell_roof_kN(a):.1f} / (pi x {D})", W1, "kN/m"))
    loads = [("tank shell + roof", W1, inner + t / 2.0)]
    # Each part split at ground level (FGL). Below ground the soil sits on both projections to the same height, so
    # it balances about the wall. Above ground the fill inside the ring is the tank pad: it carries the tank bottom
    # pressure and is checked with it in A.9 (as the issued calculation does), not in this strip check.
    for c in rw["comps"]:
        width = c.area / (c.zbot - c.ztop)
        for part, z0, z1 in (("above ground", c.ztop, min(c.zbot, 0.0)), ("below ground", max(c.ztop, 0.0), c.zbot)):
            h = z1 - z0
            if h <= 1e-9:
                continue
            label = f"{c.name}, {part}"
            if c.name.startswith("soil") and part == "above ground":
                steps.append(_s(f"Tank pad fill over the inner projection, above ground (not in this check)", "W",
                                "width x h x gamma", f"{width:.3f} x {h:.2f} x {c.gamma}", width * h * c.gamma, "kN/m",
                                note="part of the tank pad: checked with the tank pressure in A.9"))
                continue
            w = width * h * c.gamma
            loads.append((label, w, c.x))
            steps.append(_s(f"Self weight per metre: {label}", "W", "width x h x gamma",
                            f"{width:.3f} x {h:.2f} x {c.gamma}", w, "kN/m",
                            note=f"h = {h:.2f} m {'above' if part == 'above ground' else 'below'} ground level"))
    wl_op = gL * HL * t / 2.0 * (1 + 0.4 * Av)
    wl_hy = R.gw(a) * a.v("HL_hydro") * t / 2.0
    Wl = max(wl_op, wl_hy)
    steps.append(_s("Liquid on the inner half of the wall (governing)", "W_L",
                    "max(gamma_L HL t/2 (1 + 0.4 Av), gamma_w HL t/2)",
                    f"max({gL:.2f} x {HL} x {t}/2 x (1 + 0.4 x {Av}), {R.gw(a)} x {a.v('HL_hydro')} x {t}/2)", Wl, "kN/m",
                    C.API650_E_OVT))
    loads.append(("liquid", Wl, inner + t / 4.0))
    P = sum(w for _, w, _ in loads)
    M = sum(w * (b / 2.0 - x) for _, w, x in loads)
    steps.append(_s("Total vertical load per metre", "P", "sum of the loads above", " + ".join(f"{w:.2f}" for _, w, _ in loads),
                    P, "kN/m"))
    steps.append(_s("Moment about the footing centre line", "M", "sum W (b/2 - x)",
                    " + ".join(f"{w:.2f} x {b / 2 - x:+.3f}" for _, w, x in loads), M, "kNm/m",
                    note="every load in the strip, about the footing centre; the soil below ground balances on both sides"))
    Z = b ** 2 / 6.0
    p0, pm = P / b, abs(M) / Z
    steps.append(_s("Pressure from the vertical load", "P/A", "P / b", f"{P:.2f} / {b}", p0, "kPa"))
    steps.append(_s("Pressure from the moment", "M/Z", "6 M / b^2", f"6 x {abs(M):.2f} / {b}^2", pm, "kPa"))
    dl = {"max": p0 + pm, "min": p0 - pm}
    # seismic, A.5.2.2
    den, beta, bsteps = line_load_factor(g)
    mrw = R.Mrw(a)
    RE = mrw.value / den
    vend = _opt(a, "seismic_line_load")
    REg = max(RE, vend or 0.0)
    ah, ahs = Ah(a)
    weff = W1 + gL * HL * t / 2.0
    Fs = ah * weff
    lev = hw + Dft
    Pe_v, Pe_m = REg / b, 6 * Fs * lev / b ** 2
    esteps = bsteps + [mrw,
                       _s("Seismic line load on the ringwall", "R_E", "Mrw / (pi beta^2 a^2)",
                          f"{mrw.value:.0f} / (pi x {beta:.4f}^2 x {g['D'] / 2 + t / 2:.3f}^2)", RE, "kN/m",
                          C.API650_E_MRW),
                       _s("Seismic line load used", "R_E", "max(computed, vendor)",
                          f"max({RE:.2f}, {vend if vend is not None else '-'})", REg, "kN/m"),
                       ahs,
                       _s("Load on the ringwall for the base shear", "W_eff", "W1 + gamma_L HL t/2",
                          f"{W1:.2f} + {gL:.2f} x {HL} x {t}/2", weff, "kN/m"),
                       _s("Base shear on the ringwall per metre", "Fs", "Ah W_eff", f"{ah:.4f} x {weff:.2f}", Fs,
                          "kN/m", C.IS1893_AH),
                       _s("Pressure from the seismic line load", "P/A", "R_E / b", f"{REg:.2f} / {b}", Pe_v, "kPa"),
                       _s("Pressure from the base-shear moment", "M/Z", "6 Fs (h_wall + D_footing) / b^2",
                          f"6 x {Fs:.2f} x {lev:.2f} / {b}^2", Pe_m, "kPa",
                          note="lever arm from the top of the wall to the base of the footing")]
    pe = Pe_v + Pe_m
    # wind, A.5.2.3
    wd = wind(a)
    RW = wd["Mw"] / den
    fw_m = wd["Fw"] / (math.pi * D)
    Pw_v, Pw_m = RW / b, 6 * fw_m * lev / b ** 2
    wsteps = wd["steps"] + bsteps + [
        _s("Wind line load on the ringwall", "R_W", "Mw / (pi beta^2 a^2)", f"{wd['Mw']:.0f} / {den:.1f}", RW, "kN/m"),
        _s("Wind shear per metre of ringwall", "Fw/L", "Fw / (pi D)", f"{wd['Fw']:.1f} / (pi x {D})", fw_m, "kN/m"),
        _s("Pressure from the wind line load", "P/A", "R_W / b", f"{RW:.2f} / {b}", Pw_v, "kPa"),
        _s("Pressure from the wind shear moment", "M/Z", "6 (Fw/L)(h_wall + D_footing) / b^2",
           f"6 x {fw_m:.2f} x {lev:.2f} / {b}^2", Pw_m, "kPa")]
    pw = Pw_v + Pw_m
    return {"g": g, "steps": steps, "P": P, "M": M, "dl": dl, "pe": pe, "esteps": esteps, "pw": pw, "wsteps": wsteps,
            "RE": REg, "RW": RW, "W1": W1, "Wl": Wl, "Fs": Fs, "weff": weff, "ah": ah}


def _allow(a: Acc, key: Optional[str]) -> tuple[float, CalcStep]:
    q, k = a.v("sbc_net"), (_inc(a, key) if key else 1.0)
    return q * k, _s("Allowable soil pressure", "q_a", "net SBC x increase", f"{q} x {k}", q * k, "kPa", C.IS6403_BC,
                     note="the calculation compares the total pressure with the net allowable (conservative)")


def c_strip(case: str, kind: str) -> Callable[[Acc], CheckResult]:
    names = {"DL": "dead + live load", "EL": "dead + live + seismic", "WL": "dead + live + wind"}
    sec = {"DL": "A.5.2.1", "EL": "A.5.2.2", "WL": "A.5.2.3"}[case]

    def fn(a: Acc) -> CheckResult:
        s = strip(a)
        steps = list(s["steps"])
        steps.append(_s("Pressure, dead + live load", "Pmax / Pmin", "P/A +- M/Z",
                        f"{s['P'] / s['g']['b']:.2f} +- {6 * abs(s['M']) / s['g']['b'] ** 2:.2f}",
                        s["dl"]["max"], "kPa", note=f"Pmin = {s['dl']['min']:.2f} kPa"))
        add = 0.0
        key = None
        if case == "EL":
            steps += s["esteps"]
            add, key = s["pe"], "seismic_bearing_increase"
        elif case == "WL":
            steps += s["wsteps"]
            add, key = s["pw"], "wind_bearing_increase"
        cid = f"BRG-RW-{case}" + ("-MIN" if kind == "min" else "")
        if kind == "min":
            pmin = s["dl"]["min"] - add
            steps.append(_s("Minimum pressure", "Pmin", "Pmin(DL) - P(case)", f"{s['dl']['min']:.2f} - {add:.2f}",
                            pmin, "kPa", note="must not be negative (no tension under the footing)"))
            return _chk(cid, f"Ringwall footing: no tension, {names[case]}", pmin, 0.0, ">=", "kPa", C.STATICS,
                        names[case].capitalize(), steps,
                        ["Widen the footing", "Make the footing symmetric about the wall"] if pmin < 0 else [])
        pmax = s["dl"]["max"] + add
        allow, ast = _allow(a, key)
        steps += [_s("Maximum pressure", "Pmax", "Pmax(DL) + P(case)", f"{s['dl']['max']:.2f} + {add:.2f}", pmax,
                     "kPa"), ast]
        if case != "DL":
            pmin = s["dl"]["min"] - add
            steps.insert(-1, _s("Minimum pressure (for information)", "Pmin", "Pmin(DL) - P(case)",
                                f"{s['dl']['min']:.2f} - {add:.2f}", pmin, "kPa",
                                note="negative: part of the footing lifts off in this case; the calculation does not "
                                     "check this" if pmin < 0 else "no tension under the footing"))
        return _chk(cid, f"Ringwall footing soil pressure, {names[case]} ({sec})", pmax, allow, "<=", "kPa", C.IS6403_BC,
                    names[case].capitalize(), steps, ["Widen the footing"] if pmax > allow else [])
    return fn


def qmax_strip(a: Acc) -> tuple[float, str]:
    s = strip(a)
    cases = {"dead + live": s["dl"]["max"], "seismic": s["dl"]["max"] + s["pe"], "wind": s["dl"]["max"] + s["pw"]}
    k = max(cases, key=cases.get)
    return cases[k], k


# ------------------------------------------------------------------ A.5.3 footing
def _footing(a: Acc) -> dict:
    g = geometry(a)
    q, case = qmax_strip(a)
    L = max(g["inner"], g["outer"])
    D_mm = g["Dft"] * 1000.0
    dia, sp, cov = a.v("bar_dia"), a.v("spacing"), a.v("cover")
    d = D_mm - cov - dia / 2.0
    lf = a.v("lf_static")
    M = q * L ** 2 / 2.0
    Mu = lf * M
    prov = ftg.bar_area_per_m(dia, sp)
    steps = [_s("Maximum soil pressure (governing case)", "q", "A.5.2", case, q, "kPa"),
             _s("Cantilever projection", "L", "larger footing projection", f"max({g['inner']}, {g['outer']:.3f})", L, "m",
                C.GEOMETRY),
             _s("Bending moment at the wall face", "M", "q L^2 / 2", f"{q:.2f} x {L}^2 / 2", M, "kNm/m",
                note="cantilever moment; the issued sheet took q x L"),
             _s("Factored moment", "Mu", "lf M", f"{lf} x {M:.2f}", Mu, "kNm/m", C.IS456_LOADS),
             _s("Effective depth", "d", "D - cover - phi/2", f"{D_mm:.0f} - {cov} - {dia}/2", d, "mm"),
             _s("Steel provided", "Ast,prov", "(1000/s) pi phi^2/4", f"(1000/{sp}) x pi x {dia}^2/4", prov, "mm2/m",
                note="bars at the bottom face")]
    return {"q": q, "L": L, "d": d, "Mu": Mu, "lf": lf, "prov": prov, "steps": steps, "D_mm": D_mm}


def c_footing_flex(a: Acc) -> CheckResult:
    f = _footing(a)
    fck, fy = a.v("fck"), a.v("fy")
    req = ftg.ast_required(f["Mu"], fck, fy, 1000.0, f["d"])
    mn = 0.0012 * 1000.0 * f["D_mm"]
    need = max(req, mn)
    steps = f["steps"] + [
        _s("Steel required", "Ast,req", "0.5 fck/fy [1 - sqrt(1 - 4.6 Mu/(fck b d^2))] b d",
           f"0.5 x {fck}/{fy} x [1 - sqrt(1 - 4.6 x {f['Mu']:.2f}e6/({fck} x 1000 x {f['d']:.0f}^2))] x 1000 x {f['d']:.0f}",
           req, "mm2/m", C.IS456_FLEX),
        _s("Minimum steel", "Ast,min", "0.12% b D", f"0.0012 x 1000 x {f['D_mm']:.0f}", mn, "mm2/m", C.IS456_MINST),
        _s("Steel needed", "Ast", "max(Ast,req, Ast,min)", f"max({req:.0f}, {mn:.0f})", need, "mm2/m")]
    return _chk("FTG-FLEX", "Footing bottom steel (A.5.3)", need, f["prov"], "<=", "mm2/m", C.IS456_FLEX,
                "Governing", steps, ["Reduce the bar spacing", "Increase the bar diameter"] if need > f["prov"] else [])


def c_footing_shear(a: Acc) -> CheckResult:
    f = _footing(a)
    d_m = f["d"] / 1000.0
    V = f["q"] * max(f["L"] - d_m, 0.0)
    Vu = f["lf"] * V
    tv = Vu * 1000.0 / (1000.0 * f["d"])
    pt = 100.0 * f["prov"] / (1000.0 * f["d"])
    tc = ftg.tau_c(pt, a.v("fck"))
    steps = f["steps"] + [
        _s("Shear force at d from the wall face", "V", "q (L - d)", f"{f['q']:.2f} x ({f['L']} - {d_m:.3f})", V, "kN/m",
           C.IS456_SHEAR_SECTION, note="critical section at d from the face (the issued sheet took the face)"),
        _s("Factored shear", "Vu", "lf V", f"{f['lf']} x {V:.2f}", Vu, "kN/m", C.IS456_LOADS),
        _s("Shear stress", "tau_v", "Vu / (b d)", f"{Vu:.2f} x 1000 / (1000 x {f['d']:.0f})", tv, "MPa"),
        _s("Steel ratio", "pt", "100 Ast,prov / (b d)", f"100 x {f['prov']:.0f} / (1000 x {f['d']:.0f})", pt, "%"),
        _s("Permissible shear stress", "tau_c", "IS 456 Table 19", f"pt {pt:.3f} %, M{a.v('fck'):.0f}", tc, "MPa",
           C.IS456_SHEAR)]
    return _chk("FTG-SHEAR", "Footing one-way shear (A.5.3.1)", tv, tc, "<=", "MPa", C.IS456_SHEAR, "Governing",
                steps, ["Increase the footing thickness"] if tv > tc else [])


# ------------------------------------------------------------------ A.2 seismic sliding, A.3 wind
def _seis_V(a: Acc, Ws: float, liquid: bool) -> CalcStep:
    t = tank(a)
    m = R.masses(a)
    st = sei.base_shear(a.v("Ai"), a.v("Ac"), Ws, t["Wr"], t["Wf"], m.Wi if liquid else 0.0,
                        m.Wc if liquid else 0.0)
    return R._vendor_max(st, a, "seismic_shear_vendor") if liquid else st


def c_seis_slide(which: str) -> Callable[[Acc], CheckResult]:
    title = {"full": "Seismic sliding, tank full (A.2.1.3)", "full_c": "Seismic sliding, tank full, corroded (A.2.2.3)",
             "empty": "Seismic sliding, tank empty, corroded (A.2.3.3)"}[which]

    def fn(a: Acc) -> CheckResult:
        t = tank(a)
        Ws = t["Ws"] if which == "full" else t["Ws_c"]
        liquid = which != "empty"
        V = _seis_V(a, Ws, liquid)
        Vs = sei.sliding_resistance(a.v("mu"), Ws, t["Wr"], t["Wf"], R.Wp(a) if liquid else 0.0, a.v("Av"))
        fos = Vs.value / V.value
        req = _fos(a)
        steps = [V, Vs, _s("Factor of safety", "FOS", "Vs / V", f"{Vs.value:.1f} / {V.value:.1f}", fos, "-",
                           C.IS1904_STAB)]
        cid = {"full": "SEIS-SLIDE", "full_c": "SEIS-SLIDE-CORR", "empty": "SEIS-SLIDE-EMPTY"}[which]
        return _chk(cid, title, fos, req, ">=", "-", C.IS1904_STAB, "Seismic", steps,
                    ["Shear keys or anchor bolts designed for the base shear"] if fos < req else [])
    return fn


def stabilising(a: Acc, with_bottom: bool) -> tuple[float, list[CalcStep]]:
    """Corroded tank (shell + roof, bottom plate if asked) + foundation, buoyant below the water table."""
    t = tank(a)
    g = geometry(a)
    wf = fdn_weight(a, g, buoyant=True)
    tw = t["Ws_c"] + t["Wr"] + (t["Wf"] if with_bottom else 0.0)
    W = tw + wf
    return W, [_s("Tank weight, corroded" + ("" if with_bottom else " (bottom plate excluded)"), "W_t",
                  "Ws + Wr" + (" + Wf" if with_bottom else ""),
                  f"{t['Ws_c']:.1f} + {t['Wr']:.1f}" + (f" + {t['Wf']:.1f}" if with_bottom else ""), tw, "kN", C.VENDOR),
               _s("Foundation weight (ringwall, footing, soil over it)", "W_fdn",
                  "sum area x gamma x pi D_centroid", fdn_sub(a, g, True), wf, "kN", C.GEOMETRY,
                  note="buoyant below the water table" if wet(a) else "dry"),
               _s("Total stabilising weight", "W", "W_t + W_fdn", f"{tw:.1f} + {wf:.1f}", W, "kN")]


def c_wind_ot(a: Acc) -> CheckResult:
    wd = wind(a)
    W, ws = stabilising(a, with_bottom=False)
    D = a.v("D")
    Mr = W * D / 2.0
    fos = Mr / wd["Mw"]
    steps = wd["steps"] + ws + [
        _s("Resisting moment", "Mr", "W D / 2", f"{W:.1f} x {D} / 2", Mr, "kNm"),
        _s("Factor of safety", "FOS", "Mr / Mw", f"{Mr:.0f} / {wd['Mw']:.0f}", fos, "-", C.IS1904_STAB)]
    req = _fos(a)
    return _chk("WIND-OT", "Wind overturning, tank empty, corroded (A.3.3)", fos, req, ">=", "-", C.IS1904_STAB,
                "Wind", steps, ["Increase the foundation weight (wider or thicker footing)"] if fos < req else [])


def c_wind_slide(a: Acc) -> CheckResult:
    wd = wind(a)
    W, ws = stabilising(a, with_bottom=True)
    mu = a.v("mu")
    Fr = mu * W
    fos = Fr / wd["Fw"]
    steps = wd["steps"] + ws + [
        _s("Friction resisting sliding", "F_r", "mu W", f"{mu} x {W:.1f}", Fr, "kN"),
        _s("Factor of safety", "FOS", "F_r / Fw", f"{Fr:.1f} / {wd['Fw']:.1f}", fos, "-", C.IS1904_STAB,
           note="against the governing wind shear (the issued sheet divided by the IS 875 force alone)")]
    req = _fos(a)
    return _chk("WIND-SLIDE", "Wind sliding, tank empty, corroded (A.3.5)", fos, req, ">=", "-", C.IS1904_STAB,
                "Wind", steps, ["Increase the foundation weight", "Shear keys"] if fos < req else [])


# ------------------------------------------------------------------ A.6 / A.7 ringwall
def hoop(a: Acc) -> dict:
    D, hw, t = a.v("D"), a.v("wall_h"), a.v("wall_t")
    K, gs = a.v("K_lateral"), a.v("gamma_soil")
    gL = R.gammaL(a)
    p_op, p_hy = K * gL * a.v("HL"), K * R.gw(a) * a.v("HL_hydro")
    P1 = max(p_op, p_hy)
    F1 = P1 * hw
    hb = min(R.below_ground(a), hw)
    F2 = K * gs * (hw ** 2 - hb ** 2) / 2.0
    s = strip(a)
    F3 = s["ah"] * s["weff"]
    F = F1 + F2 + F3
    T = F * D / 2.0
    lf = a.v("lf_static")
    Tu = lf * T
    As = rwm.bars_area(a.v("hoop_bar_count"), a.v("hoop_bar_dia"))
    steps = [_s("Lateral pressure from the liquid (governing)", "P1", "K max(gamma_L HL, gamma_w HL_test)",
                f"{K} x max({gL:.2f} x {a.v('HL')}, {R.gw(a)} x {a.v('HL_hydro')})", P1, "kPa"),
             _s("Force from the liquid", "F1", "P1 h", f"{P1:.2f} x {hw}", F1, "kN/m"),
             _s("Force from the fill, net of the soil outside below ground", "F2", "K gamma_s (h^2 - h_below^2) / 2",
                f"{K} x {gs} x ({hw}^2 - {hb:g}^2) / 2", F2, "kN/m",
                note=f"below ground ({hb:g} m) the soil outside balances the fill inside"),
             _s("Force from the base shear", "F3", "Ah W_eff", f"{s['ah']:.4f} x {s['weff']:.2f}", F3, "kN/m",
                C.IS1893_AH),
             _s("Total horizontal force", "F", "F1 + F2 + F3", f"{F1:.2f} + {F2:.2f} + {F3:.2f}", F, "kN/m"),
             _s("Hoop tension (service)", "T", "F D / 2", f"{F:.2f} x {D} / 2", T, "kN"),
             _s("Hoop tension (factored)", "Tu", "lf T", f"{lf} x {T:.1f}", Tu, "kN", C.IS456_LOADS),
             As]
    return {"T": T, "Tu": Tu, "As": As.value, "steps": steps, "hw": hw, "t": t}


def c_hoop_pip(a: Acc) -> CheckResult:
    h = hoop(a)
    req = 1.6 * h["T"] * 1000.0 / (0.9 * a.v("fy"))
    steps = h["steps"] + [_s("Hoop steel required", "As", "1.6 T / (0.9 fy)",
                             f"1.6 x {h['T']:.1f} x 1000 / (0.9 x {a.v('fy')})", req, "mm2", C.PIP_HOOP,
                             note="T is the service hoop tension (the issued sheet used the factored T here)")]
    return _chk("RW-HOOP", "Ringwall hoop steel (A.6.2, PIP)", req, h["As"], "<=", "mm2", C.PIP_HOOP, "Governing",
                steps, ["More hoop bars", "Larger hoop bars"] if req > h["As"] else [])


def c_hoop_456(a: Acc) -> CheckResult:
    h = hoop(a)
    req = h["Tu"] * 1000.0 / (0.87 * a.v("fy"))
    steps = h["steps"] + [_s("Hoop steel required", "As", "Tu / (0.87 fy)",
                             f"{h['Tu']:.1f} x 1000 / (0.87 x {a.v('fy')})", req, "mm2", C.IS456_TENSION,
                             note="the issued sheet divided by the wall thickness and compared with the vertical bars")]
    return _chk("RW-HOOP-456", "Ringwall hoop steel for the hoop tension (A.7.1, IS 456)", req, h["As"], "<=",
                "mm2", C.IS456_TENSION, "Governing", steps,
                ["More hoop bars", "Larger hoop bars"] if req > h["As"] else [])


def c_hoop_min(a: Acc) -> CheckResult:
    h = hoop(a)
    req = 0.0025 * h["hw"] * h["t"] * 1e6
    steps = [h["steps"][-1], _s("Minimum ringwall steel", "As,min", "0.0025 h t",
                                f"0.0025 x {h['hw']} x {h['t']} x 1e6", req, "mm2", C.API650_B_RW)]
    return _chk("RW-HOOP-MIN", "Ringwall minimum hoop steel (A.6.3, API 650 B.4.2.3)", req, h["As"], "<=", "mm2",
                C.API650_B_RW, "Detailing", steps, ["More hoop bars"] if req > h["As"] else [])


def c_tension(a: Acc) -> CheckResult:
    h = hoop(a)
    sig = h["Tu"] * 1000.0 / (h["t"] * 1000.0 * h["hw"] * 1000.0)
    fck = a.v("fck")
    allow = 0.7 * math.sqrt(fck)
    steps = h["steps"] + [
        _s("Tensile stress in the concrete", "sigma", "Tu / (t h)",
           f"{h['Tu']:.1f} x 1000 / ({h['t'] * 1000:.0f} x {h['hw'] * 1000:.0f})", sig, "MPa"),
        _s("Permissible tensile stress", "f", "0.7 sqrt(fck)", f"0.7 x sqrt({fck})", allow, "MPa", C.IS456_FLEX_T)]
    return _chk("RW-TENSION", "Ringwall thickness in tension (A.7.4)", sig, allow, "<=", "MPa", C.IS456_FLEX_T,
                "Governing", steps, ["Increase the ringwall thickness"] if sig > allow else [])


def c_vert(a: Acc) -> CheckResult:
    dia, sp, t = a.v("vert_bar_dia"), a.v("vert_spacing"), a.v("wall_t")
    prov = 2.0 * 1000.0 / sp * math.pi * dia ** 2 / 4.0
    ratio = 0.0012 if dia <= 16 and a.v("fy") >= 415 else 0.0015
    req = ratio * t * 1000.0 * 1000.0
    steps = [_s("Vertical steel provided (both faces)", "Asv", "2 (1000/s) pi phi^2/4",
                f"2 x (1000/{sp}) x pi x {dia}^2/4", prov, "mm2/m"),
             _s("Minimum vertical steel per metre of wall", "Asv,min", f"{ratio * 100:.2f}% t x 1000",
                f"{ratio} x {t * 1000:.0f} x 1000", req, "mm2/m", C.IS456_WALL_MIN,
                note="0.12% for deformed bars up to 16 mm, 0.15% otherwise; per metre run of wall")]
    return _chk("RW-VERT", "Ringwall minimum vertical steel (A.7.2, IS 456 32.5)", req, prov, "<=", "mm2/m",
                C.IS456_WALL_MIN, "Detailing", steps,
                ["Reduce the vertical bar spacing"] if req > prov else [])


def c_horz(a: Acc) -> CheckResult:
    h = hoop(a)
    dia = a.v("hoop_bar_dia")
    ratio = 0.0020 if dia <= 16 and a.v("fy") >= 415 else 0.0025
    req = ratio * h["hw"] * h["t"] * 1e6
    steps = [h["steps"][-1], _s("Minimum horizontal steel over the wall height", "Ash,min", f"{ratio * 100:.2f}% h t",
                                f"{ratio} x {h['hw']} x {h['t']} x 1e6", req, "mm2", C.IS456_WALL_MIN,
                                note="0.20% for deformed bars up to 16 mm, 0.25% otherwise")]
    return _chk("RW-HORZ", "Ringwall minimum horizontal steel (A.7.2, IS 456 32.5)", req, h["As"], "<=", "mm2",
                C.IS456_WALL_MIN, "Detailing", steps, ["More hoop bars"] if req > h["As"] else [])


# ------------------------------------------------------------------ A.8 uplift
def _we(a: Acc) -> CalcStep:
    D, t, HL, Av = a.v("D"), a.v("wall_t"), a.v("HL"), a.v("Av")
    gL = R.gammaL(a)
    We = math.pi / 4.0 * (D ** 2 - (D - t) ** 2) * HL * gL * (1 - 0.4 * Av)
    return _s("Liquid over the inside of the ringwall", "We", "pi/4 (D^2 - (D - t)^2) HL gamma_L (1 - 0.4 Av)",
              f"pi/4 x ({D}^2 - {D - t:.2f}^2) x {HL} x {gL:.2f} x (1 - 0.4 x {Av})", We, "kN", C.API650_E_COUNTER,
              note="annulus from the inner face of the wall to the shell (the issued sheet took D - t/2)")


def c_uplift_pressure(a: Acc) -> CheckResult:
    p = a.v("design_pressure")
    D = a.v("D")
    U = p * math.pi * D ** 2 / 4.0
    if U <= 0:
        return CheckResult("UPL-PRESS", "Uplift from internal pressure (A.8.1)", None, None, ">=", "-",
                           C.API650_E_COUNTER, "Uplift", missing_inputs=["not applicable: no internal design pressure"])
    W, ws = stabilising(a, with_bottom=False)
    we = _we(a)
    Wd = W + we.value
    fos = Wd / U
    steps = [_s("Uplift from the design pressure", "U", "p pi D^2 / 4", f"{p} x pi x {D}^2 / 4", U, "kN",
                note="the liquid pressure on the bottom presses down; it is not an uplift (the issued sheet added it)")] \
        + ws + [we, _s("Downward force", "W_d", "W + We", f"{W:.1f} + {we.value:.1f}", Wd, "kN"),
                _s("Factor of safety", "FOS", "W_d / U", f"{Wd:.0f} / {U:.0f}", fos, "-", C.IS1904_STAB)]
    req = _fos(a)
    return _chk("UPL-PRESS", "Global uplift from internal pressure (A.8.1)", fos, req, ">=", "-", C.API650_E_COUNTER,
                "Uplift", steps, ["Increase the foundation weight"] if fos < req else [])


def c_uplift_cbr(a: Acc) -> CheckResult:
    g = geometry(a)
    Wup = a.v("uplift_mds")
    wf = fdn_weight(a, g, buoyant=True)
    we = _we(a)
    Wd = wf + we.value
    r = Wd / Wup
    req = a.v("fs_uplift")
    steps = [_s("Design uplift (tender / vendor)", "W_up", "input", f"{Wup}", Wup, "kN", C.VENDOR),
             _s("Foundation weight (ringwall, footing, soil over it)", "W_fdn", "sum area x gamma x pi D_centroid",
                fdn_sub(a, g, True), wf, "kN", C.GEOMETRY,
                note=("buoyant below the water table; " if wet(a) else "") +
                     "soil over the footing as a vertical prism; the 45 degree soil wedges are not counted"),
             we, _s("Counterbalancing weight", "W_d", "W_fdn + We", f"{wf:.1f} + {we.value:.1f}", Wd, "kN"),
             _s("Counterbalance ratio", "CBR", "W_d / W_up", f"{Wd:.0f} / {Wup:.0f}", r, "-", C.API650_E_COUNTER)]
    return _chk("UPL-CBR", "Counterbalance against the design uplift (A.8.2)", r, req, ">=", "-", C.API650_E_COUNTER,
                "Uplift", steps, ["Increase the foundation weight (wider or thicker footing)"] if r < req else [])


def _total_weight(a: Acc) -> tuple[float, list[CalcStep]]:
    t = tank(a)
    g = geometry(a)
    wf = fdn_weight(a, g, buoyant=True)
    Wl = R.Wp(a)
    W = t["Ws"] + t["Wr"] + t["Wf"] + wf + Wl
    return W, [_s("Resisting weight: tank + foundation + liquid", "W_r", "Ws + Wr + Wf + W_fdn + W_L",
                  f"{t['Ws']:.0f} + {t['Wr']:.0f} + {t['Wf']:.0f} + {wf:.0f} + {Wl:.0f}", W, "kN",
                  note="includes the full liquid weight, as the issued sheet does")]


def c_uplift_total(a: Acc) -> CheckResult:
    W, ws = _total_weight(a)
    Wup = a.v("uplift_mds")
    r = W / Wup
    steps = ws + [_s("Design uplift (tender / vendor)", "W_up", "input", f"{Wup}", Wup, "kN", C.VENDOR),
                  _s("Ratio", "W_r / W_up", "W_r / W_up", f"{W:.0f} / {Wup:.0f}", r, "-", C.API650_E_COUNTER)]
    return _chk("UPL-TOTAL", "Resisting weight with the tank full against the uplift (A.8.2)", r, 1.0, ">=", "-",
                C.API650_E_COUNTER, "Uplift", steps, [])


def c_uplift_wind(a: Acc) -> CheckResult:
    W, ws = _total_weight(a)
    wd = wind(a)
    D = a.v("D")
    Mr = W * D / 2.0
    fos = Mr / wd["Mw"]
    steps = ws + wd["steps"] + [_s("Resisting moment", "Mr", "W_r D / 2", f"{W:.0f} x {D} / 2", Mr, "kNm",
                                   note="the issued sheet left out the / 2"),
                                _s("Factor of safety", "FOS", "Mr / Mw", f"{Mr:.0f} / {wd['Mw']:.0f}", fos, "-",
                                   C.IS1904_STAB)]
    req = _fos(a)
    return _chk("UPL-WIND", "Wind overturning with the tank full (A.8.2)", fos, req, ">=", "-", C.IS1904_STAB, "Wind",
                steps, [])


# ------------------------------------------------------------------ A.9 tank pad, total pressure, settlement
def _gross(a: Acc, extra: Optional[str] = None) -> tuple[float, CalcStep]:
    q, gs = a.v("sbc_net"), a.v("gamma_soil")
    z = _opt(a, "sbc_depth")
    z = a.v("Df") if z is None else z
    k = _inc(a, "pad_bearing_increase") * (_inc(a, extra) if extra else 1.0)
    v = (q + gs * z) * k
    return v, _s("Gross bearing capacity", "q_g", "(SBC + gamma z) x factor", f"({q} + {gs} x {z}) x {k:g}", v, "kPa",
                 C.IS6403_BC)


def settle_load(a: Acc) -> tuple[float, CalcStep]:
    """Tank load for settlement (sustained): the input if given, else the vendor operating weight."""
    v = _opt(a, "settle_load")
    if v is not None:
        return v, _s("Tank load for settlement (sustained)", "W", "input", f"{v}", v, "kN", C.VENDOR,
                     note=a.inp.values["settle_load"].source or "")
    W = a.v("operating_t") * G
    return W, _s("Tank load for settlement: vendor operating weight", "W", "operating_t x g",
                 f"{a.v('operating_t')} x 9.81", W, "kN", C.VENDOR)


def pad(a: Acc, case: str) -> tuple[float, list[CalcStep]]:
    key = "hydrotest_t" if case == "hydrotest" else "operating_t"
    if case == "settlement":
        W, wstep = settle_load(a)
    else:
        W = a.v(key) * G
        wstep = _s(f"Tank load, {case} (vendor)", "W", f"{key} x g", f"{a.v(key)} x 9.81", W, "kN", C.VENDOR)
    g = geometry(a)
    gs, hw = a.v("gamma_soil"), g["hw"]
    hb = g["rw"]["hs"]
    ha = hw - hb
    q = W / g["At"] + gs * (ha + hb)
    return q, [wstep,
               _s("Tank area", "A", "pi D^2 / 4", f"pi x {g['D']}^2 / 4", g["At"], "m2", C.GEOMETRY),
               _s("Bearing pressure under the tank at footing level", "q_p",
                  "W / A + gamma_s h_above + gamma_s h_below",
                  f"{W:.0f} / {g['At']:.2f} + {gs} x {ha:.2f} + {gs} x {hb:.2f}", q, "kPa", C.STATICS,
                  note=f"h_above = {ha:.2f} m tank pad fill above ground, h_below = {hb:.2f} m soil from ground "
                       "level down to the top of the footing")]


def c_pad(case: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        q, steps = pad(a, case)
        allow, st = _gross(a, "hydro_bearing_increase" if case == "hydrotest" else None)
        cid = "BRG-PAD-HYDROTEST" if case == "hydrotest" else "BRG-PAD-OPERATING"
        return _chk(cid, f"Bearing pressure under the tank, {case} (A.9.1)", q, allow, "<=", "kPa", C.IS6403_BC,
                    case.capitalize(), steps + [st], ["Improve the ground further (higher SBC)"] if q > allow else [])
    return fn


def ring_pressure(a: Acc, buoyant: bool, case: str = "governing") -> tuple[float, list[CalcStep]]:
    g = geometry(a)
    wr = fdn_weight(a, g, buoyant=buoyant)
    Wop, Why = a.v("operating_t") * G, a.v("hydrotest_t") * G
    W = settle_load(a)[0] if case == "settlement" else {"operating": Wop, "hydrotest": Why}.get(case, max(Wop, Why))
    q = wr / g["Af"] + W / g["At"]
    return q, [_s("Area of the ringwall footing", "A_f", "pi/4 (D_out^2 - D_in^2)",
                  f"pi/4 x ({g['d_out']:.2f}^2 - {g['d_in']:.2f}^2)", g["Af"], "m2", C.GEOMETRY),
               _s("Ringwall, footing and soil weight", "W_rw", "sum area x gamma x pi D_centroid",
                  fdn_sub(a, g, buoyant), wr, "kN", C.GEOMETRY,
                  note="buoyant below the water table" if buoyant else "dry"),
               _s("Pressure below the ringwall footing", "q", "W_rw / A_f + W_tank / A",
                  f"{wr:.0f} / {g['Af']:.2f} + {W:.0f} / {g['At']:.2f}", q, "kPa",
                  note=f"tank load: {'the larger of operating and hydrotest' if case == 'governing' else 'for settlement (sustained)' if case == 'settlement' else case}")]


def c_ring_total(a: Acc) -> CheckResult:
    q, steps = ring_pressure(a, buoyant=False)
    allow, st = _gross(a)
    return _chk("BRG-RW-TOTAL", "Total pressure below the ringwall footing (A.9.1)", q, allow, "<=", "kPa",
                C.IS6403_BC, "Governing", steps + [st], ["Widen the footing", "Improve the ground"] if q > allow else [])


def _effsub(g: float, z0: float, z1: float, zw: float, GW: float = GW) -> str:
    dry = max(min(z1, zw) - z0, 0.0)
    sub = max(z1 - max(z0, zw), 0.0)
    parts = ([f"{g} x {dry:g}"] if dry > 1e-9 else []) + ([f"({g} - {GW}) x {sub:g}"] if sub > 1e-9 else [])
    return " + ".join(parts) or "0"


def settlement(a: Acc) -> Optional[dict]:
    """A.9.2 immediate (annulus) + A.9.3 consolidation of the treated layer. None if Cc / e0 are not given."""
    cc, e0 = _opt(a, "cc_layer"), _opt(a, "e0_layer")
    if cc is None or e0 is None:
        return None
    g = geometry(a)
    Es, nu, B = a.v("Es"), a.v("nu"), g["b"]
    q, psteps = pad(a, "settlement")
    n = g["d_in"] / g["d_out"]
    k = B * (1 - nu ** 2) * (1 - n ** 2) / Es * 1000.0
    si_c, si_e = q * k, 0.64 * q * k
    H = _opt(a, "improve_depth")
    if H is None:
        raise Missing(["improve_depth"])
    w = wet(a)
    dq, rsteps = ring_pressure(a, buoyant=w, case="settlement")
    # initial effective stress at the depth where the stress increase is taken (bottom of the layer, z = H below the
    # footing): the soil above the footing level counts too (the issued sheet took the layer alone, gamma H)
    Df, zw, gs, gfill = a.v("Df"), a.v("gwt_depth"), a.v("gamma_soil"), a.v("fill_gamma")

    def eff(g, z0, z1):
        dry = max(min(z1, zw) - z0, 0.0)
        sub = max(z1 - max(z0, zw), 0.0)
        return g * dry + (g - R.gw(a)) * sub
    s_over, s_lay = eff(gs, 0.0, Df), eff(gfill, Df, Df + H)
    s0 = s_over + s_lay
    ds_c = dq * (B / (B + H)) ** 2
    ds_e = 0.65 * ds_c
    f = cc * H / (1 + e0) * 1000.0
    sc_c = f * math.log10((s0 + ds_c) / s0)
    sc_e = f * math.log10((s0 + ds_e) / s0)
    steps = psteps + [
        _s("Ratio of footing diameters", "n", "D_in / D_out", f"{g['d_in']:.2f} / {g['d_out']:.2f}", n, "-",
           C.GEOMETRY),
        _s("Immediate settlement, centre", "Si,c", "q B (1 - nu^2) Ic (1 - n^2) / Es, Ic = 1.0",
           f"{q:.1f} x {B} x (1 - {nu}^2) x 1.0 x (1 - {n:.3f}^2) / {Es:.0f} x 1000", si_c, "mm", C.IS8009_IMM,
           note="x 1000: m to mm"),
        _s("Immediate settlement, edge", "Si,e", "same with Ic = 0.64", f"0.64 x {si_c:.2f}", si_e, "mm",
           C.IS8009_IMM)] \
        + rsteps + [
        _s("Initial effective stress at the bottom of the layer", "sigma0", "gamma'_soil Df + gamma'_layer H",
           f"{_effsub(gs, 0.0, Df, zw, R.gw(a))} + {_effsub(gfill, Df, Df + H, zw, R.gw(a))}", s0, "kPa", C.EFF_STRESS,
           note=("effective weights below the water table; " if w else "") + "includes the soil above the footing "
                "level (the issued sheet took gamma H of the layer alone)"),
        _s("Stress increase, centre", "d_sigma,c", "q (B / (B + H))^2", f"{dq:.1f} x ({B} / ({B} + {H}))^2", ds_c,
           "kPa", C.LOAD_SPREAD),
        _s("Stress increase, edge", "d_sigma,e", "0.65 d_sigma,c", f"0.65 x {ds_c:.2f}", ds_e, "kPa", C.LOAD_SPREAD,
           note="edge factor 0.65, as in the issued calculation"),
        _s("Consolidation settlement, centre", "Sc,c", "Cc H / (1 + e0) log10((sigma0 + d_sigma) / sigma0)",
           f"{cc} x {H} / (1 + {e0}) x log10(({s0:.1f} + {ds_c:.2f}) / {s0:.1f}) x 1000", sc_c, "mm", C.IS8009_CONS),
        _s("Consolidation settlement, edge", "Sc,e", "same with d_sigma,e",
           f"{cc} x {H} / (1 + {e0}) x log10(({s0:.1f} + {ds_e:.2f}) / {s0:.1f}) x 1000", sc_e, "mm", C.IS8009_CONS)]
    return {"centre": si_c + sc_c, "edge": si_e + sc_e, "diff": (si_c - si_e) + (sc_c - sc_e), "steps": steps}


def c_settle(which: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        st = settlement(a)
        if st is None:
            return R.c_settle(which)(a)
        lim = {"centre": "limit_centre", "edge": "limit_edge", "diff": "limit_diff"}[which]
        label = {"centre": "Total settlement, centre (A.9)", "edge": "Total settlement, edge (A.9)",
                 "diff": "Differential settlement, centre to edge (A.9)"}[which]
        cid = {"centre": "SET-CENTRE", "edge": "SET-EDGE", "diff": "SET-DIFF"}[which]
        sv = {x.symbol: x.value for x in st["steps"]}
        sub = {"centre": f"{sv['Si,c']:.2f} + {sv['Sc,c']:.2f}", "edge": f"{sv['Si,e']:.2f} + {sv['Sc,e']:.2f}",
               "diff": f"({sv['Si,c']:.2f} - {sv['Si,e']:.2f}) + ({sv['Sc,c']:.2f} - {sv['Sc,e']:.2f})"}[which]
        steps = st["steps"] + [_s(label, "S", {"centre": "Si,c + Sc,c", "edge": "Si,e + Sc,e",
                                               "diff": "(Si,c - Si,e) + (Sc,c - Sc,e)"}[which], sub, st[which], "mm",
                                  C.IS8009_CONS)]
        return _chk(cid, label, st[which], a.v(lim), "<=", "mm", C.PROJECT_SPEC, "Operating", steps,
                    ["Deeper or stiffer ground improvement"] if st[which] > a.v(lim) else [])
    return fn


# ------------------------------------------------------------------ 9.4 bearing capacity of the treated ground
def c_sbc(a: Acc) -> CheckResult:
    qw, qs, phi = _opt(a, "sbc_weak"), _opt(a, "sbc_fill"), _opt(a, "fill_phi")
    if qw is None or qs is None or phi is None:
        return R.c_sbc_support(a)
    B = a.v("footing_b")
    H = a.v("improve_depth")
    Hcr = B * math.tan(math.radians(45 + phi / 2.0))
    r = min(H / Hcr, 1.0)
    steps = [_s("Depth of the failure zone", "Hcr", "B tan(45 + phi/2)", f"{B} x tan(45 + {phi}/2)", Hcr, "m",
                C.SOIL_PROPORTIONAL),
             _s("Treated layer thickness", "H", "input", f"{H}", H, "m", C.GEOMETRY)]
    caps = []
    for lab, w, s in (("shear", qw, qs), ("settlement", _opt(a, "sbc_weak_settle"), _opt(a, "sbc_fill_settle"))):
        if w is None or s is None:
            continue
        q = w + (s - w) * r
        caps.append(q)
        steps.append(_s(f"Bearing capacity achieved ({lab} criterion)", "q", "q_weak + (q_layer - q_weak) H / Hcr",
                        f"{w:.1f} + ({s:.1f} - {w:.1f}) x {H} / {Hcr:.2f}", q, "kPa", C.SOIL_PROPORTIONAL))
    cap = min(caps)
    return _chk("BRG-SBC-SUPPORT", "Design SBC supported by the treated ground (9.4)", a.v("sbc_net"), cap, "<=", "kPa",
                C.SOIL_PROPORTIONAL, "Soil", steps, ["Thicker treated layer", "Lower design SBC"]
                if a.v("sbc_net") > cap else [])


# ------------------------------------------------------------------ 9.5 immediate settlement (Steinbrenner)
def _stein(Bp: float, Lp: float, H: float, nu: float) -> tuple[float, float, float]:
    M, N = Lp / Bp, H / Bp
    a1 = math.sqrt(M ** 2 + 1)
    a2 = math.sqrt(M ** 2 + N ** 2)
    a3 = math.sqrt(M ** 2 + N ** 2 + 1)
    I1 = (M * math.log((1 + a1) * a2 / (M * (1 + a3))) + math.log((M + a1) * math.sqrt(1 + N ** 2) / (M + a3))) / math.pi
    I2 = N / (2 * math.pi) * math.atan(M / (N * a3))
    return I1, I2, I1 + (1 - 2 * nu) / (1 - nu) * I2


def stein(a: Acc) -> dict:
    g = geometry(a)
    Es, nu = a.v("Es"), a.v("nu")
    hi = _opt(a, "improve_depth")
    if hi is None:
        rows = a.table("soil_layers")
        hi = max(sum(float(r.get("thickness_m") or 0) for r in rows) - a.v("Df"), 0.1)
    H = hi + a.v("Df")
    q, _ = pad(a, "operating")
    rq, _ = ring_pressure(a, buoyant=False, case="operating")
    D, b = g["D"], g["b"]
    out, steps = {}, []
    for key, lab, Bp, Lp, m, qq, HH in (
            ("tank_c", "tank centre", D / 2, D / 2, 4, q, H),
            ("tank_e", "tank edge (middle of a side)", D / 2, D, 2, q, H),
            ("ring", "ringwall footing", b / 2, math.pi * D / 2, 4, rq, hi)):
        I1, I2, Is = _stein(Bp, Lp, HH, nu)
        s = qq * Bp * (1 - nu ** 2) / Es * m * Is * 1000.0
        out[key] = s
        steps.append(_s(f"Immediate settlement, {lab}", "dH", "q B' (1 - nu^2)/Es x m x (I1 + (1-2nu)/(1-nu) I2)",
                        f"{qq:.1f} x {Bp:.3f} x (1 - {nu}^2) / {Es:.0f} x {m} x ({I1:.4f} + {(1 - 2 * nu) / (1 - nu):.3f}"
                        f" x {I2:.4f}) x 1000", s, "mm", C.STEINBRENNER,
                        note=f"B' = {Bp:.3f} m, L' = {Lp:.2f} m, layer {HH} m; flexible (no rigidity reduction)"))
    out["steps"] = steps
    return out


def c_stein(which: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        s = stein(a)
        D = a.v("D")
        if which == "edge":
            v = s["tank_e"] + s["ring"]
            return _chk("SET-IMM-EDGE", "Immediate edge settlement, tank + ringwall (9.54)", v, 300.0, "<=", "mm",
                        C.API650_SETTLE, "Operating", s["steps"] + [
                            _s("Total edge settlement", "S_e", "tank edge + ringwall", f"{s['tank_e']:.2f} + {s['ring']:.2f}",
                               v, "mm", note="limit 300 mm for a fixed-roof tank (9.50)")], [])
        v = abs(s["tank_e"] - s["ring"])
        lim = math.pi * D * 1000.0 / 300.0
        return _chk("SET-IMM-DIFF", "Immediate differential settlement, tank edge to ringwall (9.54)", v, lim, "<=", "mm",
                    C.API650_SETTLE, "Operating", s["steps"] + [
                        _s("Differential settlement", "dS", "|tank edge - ringwall|",
                           f"|{s['tank_e']:.2f} - {s['ring']:.2f}|", v, "mm", C.STEINBRENNER),
                        _s("Limit as used in the calculation", "dS,lim", "pi D / 300", f"pi x {D} x 1000 / 300", lim, "mm",
                           C.API650_SETTLE)], [])
    return fn


# ------------------------------------------------------------------ the plan
def _num(inp, key: str) -> Optional[float]:
    f = inp.values.get(key)
    try:
        return None if f is None or f.value in (None, "") else float(f.value)
    except (TypeError, ValueError):
        return None


def plan(inp) -> list[tuple[str, str, Callable[[Acc], CheckResult]]]:
    """The checks of the calculation for this design. A check about an action the design does not have (no internal
    pressure, no design uplift) is left out, as the calculation would."""
    n = _num(inp, "n_anchors")
    n_anchors = None if n is None else int(n)
    p = [
        ("SEIS-SLIDE", "Seismic sliding, tank full (A.2.1.3)", c_seis_slide("full")),
        ("SEIS-SLIDE-CORR", "Seismic sliding, tank full, corroded (A.2.2.3)", c_seis_slide("full_c")),
        ("SEIS-SLIDE-EMPTY", "Seismic sliding, tank empty (A.2.3.3)", c_seis_slide("empty")),
        ("WIND-OT", "Wind overturning, tank empty (A.3.3)", c_wind_ot),
        ("WIND-SLIDE", "Wind sliding, tank empty (A.3.5)", c_wind_slide),
        ("BRG-RW-DL", "Ringwall footing pressure, DL + LL (A.5.2.1)", c_strip("DL", "max")),
        ("BRG-RW-EL", "Ringwall footing pressure, DL + LL + EL (A.5.2.2)", c_strip("EL", "max")),
        ("BRG-RW-WL", "Ringwall footing pressure, DL + LL + WL (A.5.2.3)", c_strip("WL", "max")),
        ("FTG-FLEX", "Footing bottom steel (A.5.3)", c_footing_flex),
        ("FTG-SHEAR", "Footing one-way shear (A.5.3.1)", c_footing_shear),
        ("RW-HOOP", "Ringwall hoop steel, PIP (A.6.2)", c_hoop_pip),
        ("RW-HOOP-MIN", "Ringwall minimum steel, API 650 (A.6.3)", c_hoop_min),
        ("RW-HOOP-456", "Ringwall hoop steel, IS 456 (A.7.1)", c_hoop_456),
        ("RW-VERT", "Ringwall minimum vertical steel (A.7.2)", c_vert),
        ("RW-HORZ", "Ringwall minimum horizontal steel (A.7.2)", c_horz),
        ("RW-TENSION", "Ringwall thickness in tension (A.7.4)", c_tension),
        ("UPL-PRESS", "Global uplift from internal pressure (A.8.1)", c_uplift_pressure),
        ("UPL-CBR", "Counterbalance against the design uplift (A.8.2)", c_uplift_cbr),
        ("UPL-TOTAL", "Resisting weight, tank full, against the uplift (A.8.2)", c_uplift_total),
        ("UPL-WIND", "Wind overturning, tank full (A.8.2)", c_uplift_wind),
        ("BRG-PAD-HYDROTEST", "Bearing pressure under the tank, hydrotest (A.9.1)", c_pad("hydrotest")),
        ("BRG-PAD-OPERATING", "Bearing pressure under the tank, operating (A.9.1)", c_pad("operating")),
        ("BRG-RW-TOTAL", "Total pressure below the ringwall footing (A.9.1)", c_ring_total),
        ("SET-CENTRE", "Total settlement, centre (A.9)", c_settle("centre")),
        ("SET-EDGE", "Total settlement, edge (A.9)", c_settle("edge")),
        ("SET-DIFF", "Differential settlement (A.9)", c_settle("diff")),
        ("BRG-SBC-SUPPORT", "Design SBC supported by the treated ground (9.4)", c_sbc),
        ("SET-IMM-EDGE", "Immediate edge settlement (9.54)", c_stein("edge")),
        ("SET-IMM-DIFF", "Immediate differential settlement (9.54)", c_stein("diff")),
    ]
    if n_anchors == 0:
        p.insert(3, ("ANCH-J", "Anchorage ratio J (unanchored)", R.c_j))
    drop = set()
    if (_num(inp, "design_pressure") or 0.0) <= 0.0 and "design_pressure" in inp.values:
        drop.add("UPL-PRESS")
    if (_num(inp, "uplift_mds") or 0.0) <= 0.0 and "uplift_mds" in inp.values:
        drop |= {"UPL-CBR", "UPL-TOTAL"}
    return [x for x in p if x[0] not in drop]
