"""Check plans for the foundation methods other than the ringwall with strip footing.

  ringwall        ringwall bearing directly on the soil (the strip checks with b = wall thickness)
  raft            RCC raft: rigid-method bearing and eccentricity, plate bending (Winkler FE or
                  rigid closed form), shear at d from the shell line, settlement of the raft
  piled_ringwall  piles on the ringwall centreline; the ringwall spans between piles as a closed
                  continuous ring beam; the tank floor rests on the pad (soil checks kept)
  piled_raft      square pile grid under a raft; piles carry the whole load (raft-soil contact
                  ignored, conservative); punching over piles; flat-slab bending
  other           tank-level checks only; foundation checks are the engineer's

Pile capacities are always the engineer's inputs (geotech report / load tests).
"""
from __future__ import annotations

import functools
import math
from typing import Callable, Optional

from ..core import clauses as C
from ..core.inputs import Units
from ..core.result import CalcStep, CheckResult
from ..modules import bearing as brg
from ..modules import footing as ftg
from ..modules import piles as pl
from ..modules import plate as plate
from ..modules import plate_fe as pfe
from ..modules import quantities as qty
from ..modules import stability as stab
from . import run as R
from .run import Acc, DesignInput, Missing, GW

Plan = list[tuple[str, str, Callable[[Acc], CheckResult]]]

_fe_solve = functools.lru_cache(maxsize=512)(pfe.solve)          # same raft model -> same answer
_rigid_env = functools.lru_cache(maxsize=512)(plate.envelope)


# ------------------------------------------------------------------ shared helpers
def raft(a: Acc) -> dict:
    D, proj, t = a.v("D"), a.v("raft_proj"), a.v("raft_t")
    Dr = D + 2 * proj
    A = math.pi * Dr * Dr / 4
    gc = a.v("gamma_c")
    return {"Dr": Dr, "A": A, "t": t, "Df": a.v("raft_Df"), "gc": gc, "W": A * t * gc,
            "Z": math.pi * Dr ** 3 / 32, "proj": proj}


def raft_buoyant_weight(a: Acc, rf: dict) -> float:
    gwt = a.v("gwt_depth")
    top, bot = rf["Df"] - rf["t"], rf["Df"]
    sub = max(0.0, bot - max(top, gwt)) if gwt < bot else 0.0
    return rf["W"] - R.gw(a) * rf["A"] * sub


def slab_flex(cid: str, name: str, Mu: float, t: float, a: Acc, dia_key: str, sp_key: str, case: str,
              steps: list[CalcStep], clause, face: str) -> CheckResult:
    """Steel per metre for a slab face; Mu above the singly reinforced limit is a FAIL."""
    cover, dia = a.v("cover"), a.v(dia_key)
    d = t * 1000 - cover - 1.5 * dia          # inner layer of a two-way mesh
    if d <= 0:
        raise ValueError("Effective depth is not positive: slab thinner than cover + bars")
    fck, fy = a.v("fck"), a.v("fy")
    Mlim = ftg.mu_limit(fck, fy, 1000.0, d)
    sd = CalcStep("Effective depth (inner layer)", "d", "t - cover - 1.5 phi",
                  f"{t * 1000:.0f} - {cover} - 1.5 x {dia}", d, "mm", C.STATICS)
    if Mu > Mlim:
        return CheckResult(cid, name + ": section depth", Mu, Mlim, "<=", "kNm/m", C.IS456_FLEX, case,
                           steps=steps + [sd, CalcStep("Limiting moment", "Mu,lim", "0.36 fck b xu,max (d - 0.42 xu,max)",
                                                       f"d = {d:.0f}", Mlim, "kNm/m", C.IS456_FLEX)],
                           corrective_actions=["Increase raft thickness"])
    req = ftg.ast_required(Mu, fck, fy, 1000.0, d) if Mu > 0 else 0.0
    mn = 0.0012 * 1000 * t * 1000
    prov = ftg.bar_area_per_m(dia, a.v(sp_key))
    steps = steps + [sd,
                     CalcStep("Steel required (flexure)", "Ast,req", "0.5 fck/fy [1 - sqrt(1 - 4.6 Mu/(fck b d^2))] b d",
                              f"Mu = {Mu:.1f}, d = {d:.0f}", req, "mm2/m", C.IS456_FLEX),
                     CalcStep("Minimum steel (applied to each face)", "Ast,min", "0.12% b D",
                              f"0.0012 x 1000 x {t * 1000:.0f}", mn, "mm2/m", C.IS456_MINST,
                              note="IS 456 gives 0.12% as a total; applying it to each face of a thick raft is "
                                   "a conservative choice the engineer can relax"),
                     CalcStep(f"Steel provided ({face})", "Ast,prov", "(1000/s) pi phi^2/4",
                              f"(1000/{a.v(sp_key)}) x pi x {dia}^2/4", prov, "mm2/m", C.STATICS)]
    need = max(req, mn)
    return CheckResult(cid, name, need, prov, "<=", "mm2/m", clause, case, steps=steps,
                       corrective_actions=[] if prov >= need else
                       [f"Reduce {face} bar spacing", f"Increase {face} bar diameter", "Increase raft thickness"])


def _worst(results: list[CheckResult]) -> CheckResult:
    return max(results, key=lambda r: (r.numeric_pass is False, r.utilisation or 0.0))


# ------------------------------------------------------------------ raft
def raft_plate_loads(a: Acc, case: str) -> tuple[float, float, list[CalcStep]]:
    D = a.v("D")
    Rt = D / 2
    head = R.gw(a) * a.v("HL_hydro") if case == "hydrotest" else R.gammaL(a) * a.v("HL")
    wf = R.Wf(a) / (math.pi * Rt * Rt)
    w = head + wf
    P = R.shell_roof_kN(a) / (math.pi * D)
    return w, P, [CalcStep("Pressure on the raft inside the shell", "w", "liquid head + bottom plate",
                           f"{head:.1f} + {wf:.2f}", w, "kPa", C.STATICS),
                  CalcStep("Shell + roof line load", "P", "(Ws + Wr) / (pi D)", f"{R.shell_roof_kN(a):.0f} / (pi x {D})",
                           P, "kN/m", C.STATICS)]


def raft_analysis(a: Acc, case: str) -> dict:
    rf = raft(a)
    w, P, steps = raft_plate_loads(a, case)
    Rt, Rr = a.v("D") / 2, rf["Dr"] / 2
    model = a.v("raft_model")
    if model.startswith("flexible"):
        E = 5000 * math.sqrt(a.v("fck")) * 1000
        m = pfe.WinklerRaft(Rt, Rr, rf["t"], E, a.v("nu_c"), a.v("ks"), w, P, rf["t"] * rf["gc"])
        res = _fe_solve(m)
        steps += [CalcStep("Concrete modulus", "Ec", "5000 sqrt(fck)", f"5000 x sqrt({a.v('fck')})", E / 1000, "MPa",
                           C.IS456_EC),
                  CalcStep("Raft on springs: relative stiffness", "beta", "(ks / 4 D)^0.25",
                           f"ks = {a.v('ks')}, D = Ec t^3 / 12(1 - nu^2)", res.beta, "1/m", C.PLATE_AXI,
                           note=f"bending decays over about {math.pi / res.beta:.1f} m from the shell line"),
                  CalcStep("Peak contact pressure (incl. raft weight)", "q_c,max", "ks w_max + gamma_c t", "",
                           res.q_max, "kPa", C.PLATE_AXI)]
        if res.q_min < 0:
            steps.append(CalcStep("Minimum contact pressure", "q_c,min", "ks w_min + gamma_c t", "lift-off predicted",
                                  res.q_min, "kPa", C.PLATE_AXI, note="springs in tension: results need review"))
        return {"pos": res.m_pos, "r_pos": res.r_pos, "neg": res.m_neg, "r_neg": res.r_neg,
                "Q": res.shear_at, "q_contact": res.q_max, "steps": steps, "model": "Winkler plate (FE)"}
    q = plate.balanced_q(Rt, Rr, w, P)
    L = plate.PlateLoads(Rt, Rr, w, P, q, a.v("nu_c"))
    env = _rigid_env(L)
    steps.append(CalcStep("Uniform contact pressure (net of raft weight)", "q", "(w R^2 + 2 P R) / Rr^2",
                          f"w = {w:.1f}, P = {P:.1f}, R = {Rt}, Rr = {Rr}", q, "kPa", C.IS2950_RIGID))
    return {"pos": env.m_pos, "r_pos": env.r_pos, "neg": env.m_neg, "r_neg": env.r_neg,
            "Q": lambda r: plate.moments(L, r)[2], "q_contact": q + rf["t"] * rf["gc"], "steps": steps,
            "model": "rigid raft, free circular plate"}


def c_raft_bearing(case: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        rf = raft(a)
        W = Units.tonne_to_kN(a.v("hydrotest_t" if case == "hydrotest" else "operating_t")) + rf["W"]
        q = W / rf["A"]
        steps = [CalcStep("Vertical load (tank + raft)", "P", "W_tank + A t gamma_c",
                          f"{W - rf['W']:.0f} + {rf['W']:.0f}", W, "kN", C.STATICS),
                 CalcStep("Average gross pressure", "q_avg", "P / A", f"{W:.0f} / {rf['A']:.1f}", q, "kPa",
                          C.IS2950_RIGID)]
        qmax = q
        if case == "seismic":
            M = R.Ms(a)
            qmax = q + M.value / rf["Z"]
            steps += [M, CalcStep("Max gross pressure", "q_max", "P/A + Ms/Z, Z = pi Dr^3/32",
                                  f"{q:.1f} + {M.value:.0f} / {rf['Z']:.1f}", qmax, "kPa", C.IS2950_RIGID)]
        elif case == "operating" and a.v("raft_model").startswith("flexible"):
            an = raft_analysis(a, "operating")
            steps += an["steps"][-2:]
            if an["q_contact"] > qmax:
                qmax = an["q_contact"]
                steps.append(CalcStep("Design gross pressure", "q_max", "peak contact pressure (Winkler)", "",
                                      qmax, "kPa", C.PLATE_AXI))
        key = {"seismic": "seismic_bearing_increase", "hydrotest": "hydro_bearing_increase"}.get(case)
        inc = a.v(key) if key else 1.0
        allow = brg.gross_allowable(a.v("sbc_net"), a.v("gamma_soil"), rf["Df"], inc,
                                    a.inp.values[key].source if key else "")
        steps.append(CalcStep("Gross allowable", "q_ga", "k x SBC_net + gamma Df",
                              f"{inc} x {a.v('sbc_net')} + {a.v('gamma_soil')} x {rf['Df']}", allow.value_kPa,
                              "kPa", C.IS6403_BC))
        r = brg.bearing_check(f"RAFT-BRG-{case.upper()}", brg.Pressure(qmax, "gross"), allow, case.capitalize(), steps)
        r.name = f"Raft bearing, {case}"
        if r.numeric_pass is False:
            r.corrective_actions = ["Increase the raft projection (more area)", "Ground improvement under the raft",
                                    "Piled raft"]
        return r
    return fn


def c_raft_ecc(a: Acc) -> CheckResult:
    rf = raft(a)
    W = Units.tonne_to_kN(a.v("operating_t")) + rf["W"]
    M = R.Ms(a)
    e = M.value / W
    return CheckResult("RAFT-ECC", "Raft in full contact under seismic moment (e <= Dr/8)", e, rf["Dr"] / 8, "<=", "m",
                       C.IS2950_RIGID, "Seismic",
                       steps=[M, CalcStep("Eccentricity", "e", "Ms / P", f"{M.value:.0f} / {W:.0f}", e, "m", C.STATICS),
                              CalcStep("Kern radius of a circle", "Dr/8", "Dr / 8", f"{rf['Dr']:.2f} / 8", rf["Dr"] / 8,
                                       "m", C.STATICS)],
                       corrective_actions=[] if e <= rf["Dr"] / 8 else ["Increase the raft diameter"])


def c_raft_flex(face: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        out = []
        for case in ("operating", "hydrotest"):
            an = raft_analysis(a, case)
            M = an["pos"] if face == "bottom" else an["neg"]
            r_at = an["r_pos"] if face == "bottom" else an["r_neg"]
            lf = a.v("lf_static")
            steps = an["steps"] + [CalcStep(f"Design moment ({'sagging' if face == 'bottom' else 'hogging'})", "M",
                                            f"max(|Mr|, |Mt|), {an['model']}", f"at r = {r_at:.2f} m", M, "kNm/m",
                                            C.PLATE_AXI),
                                   CalcStep("Factored moment", "Mu", "lf M", f"{lf} x {M:.4g}", lf * M, "kNm/m",
                                            C.IS456_LOADS)]
            dk, sk = ("raft_bot_dia", "raft_bot_spacing") if face == "bottom" else ("raft_top_dia", "raft_top_spacing")
            out.append(slab_flex(f"RAFT-FLEX-{'BOT' if face == 'bottom' else 'TOP'}",
                                 f"Raft {face} steel", lf * M, raft(a)["t"], a, dk, sk, case.capitalize(), steps,
                                 C.IS456_FLEX, face))
        r = _worst(out)
        r.steps.append(CalcStep("Note", "-", "axisymmetric loads only", "plate under the liquid and shell loads",
                                0.0, "-", C.PLATE_AXI,
                                note="the seismic overturning moment is not in the plate model; check the edge "
                                     "zone for seismic bending separately"))
        return r
    return fn


def c_raft_shear(a: Acc) -> CheckResult:
    rf = raft(a)
    out = []
    for case in ("operating", "hydrotest"):
        an = raft_analysis(a, case)
        Rt = a.v("D") / 2
        dia = max(a.v("raft_bot_dia"), a.v("raft_top_dia"))
        d = rf["t"] * 1000 - a.v("cover") - 1.5 * dia
        if d <= 0:
            raise ValueError("Effective depth is not positive")
        cands = [(r, abs(an["Q"](r))) for r in (Rt - d / 1000, Rt + d / 1000) if 0 < r < rf["Dr"] / 2]
        r_c, Q = max(cands, key=lambda x: x[1])
        Vu = a.v("lf_static") * Q
        tv = Vu * 1000 / (1000 * d)
        Ast = min(ftg.bar_area_per_m(a.v("raft_bot_dia"), a.v("raft_bot_spacing")),
                  ftg.bar_area_per_m(a.v("raft_top_dia"), a.v("raft_top_spacing")))
        pt = 100 * Ast / (1000 * d)
        tc = ftg.tau_c(pt, a.v("fck"))
        out.append(CheckResult("RAFT-SHEAR", "Raft shear at d from the shell line", tv, tc, "<=", "MPa", C.IS456_SHEAR,
                               case.capitalize(), steps=an["steps"] + [
                                   CalcStep("Radial shear at d from the shell", "V", "plate equilibrium",
                                            f"r = {r_c:.2f} m", Q, "kN/m", C.PLATE_AXI),
                                   CalcStep("Nominal shear stress", "tau_v", "lf V / (b d)",
                                            f"{a.v('lf_static')} x {Q:.1f}e3 / (1000 x {d:.0f})", tv, "MPa", C.IS456_SHEAR),
                                   CalcStep("Concrete shear strength", "tau_c", "IS 456 Table 19",
                                            f"pt = {pt:.3f}% (smaller face)", tc, "MPa", C.IS456_SHEAR)],
                               corrective_actions=[] if tv <= tc else ["Increase raft thickness",
                                                                        "Increase raft steel (raises tau_c)"]))
    return _worst(out)


def c_raft_sbc(a: Acc) -> CheckResult:
    if str(a.opt("sbc_basis") or "").startswith("presumptive"):
        return R.presumptive_sbc_check(a)
    rep = R.report_sbc_check(a)
    if rep is not None:
        return rep
    if a.opt("sbc_basis") == "improved":
        return R.c_sbc_support(a)
    rf = raft(a)
    B, Df, gwt = rf["Dr"], rf["Df"], a.v("gwt_depth")
    gamma, gsat = a.v("gamma_soil"), a.v("gamma_sat")
    W = 1.0 if gwt >= Df + B else (0.5 if gwt <= Df else 0.5 + 0.5 * (gwt - Df) / B)
    g_above = gamma if gwt >= Df else ((gamma * gwt + (gsat - R.gw(a)) * (Df - gwt)) / Df if Df > 0 else gamma)
    r = brg.is6403_strip(B, Df, gamma, a.v("cohesion"), a.v("phi"), a.v("shear_mode"), a.v("fs_bearing"),
                         water_factor=W, gamma_above=g_above, shape=(1.3, 1.2, 0.6))
    chk = brg.sbc_consistency_check(a.v("sbc_net"), r)
    chk.name = "Design SBC supported by IS 6403 shear capacity (circular raft)"
    return chk


def c_raft_overturning(a: Acc) -> CheckResult:
    rf = raft(a)
    r = stab.overturning_anchored(a.v("D"), R.Wp(a), R.Wf(a), R.shell_roof_kN(a), raft_buoyant_weight(a, rf), 0.0,
                                  R.Ms(a).value,
                                  a.v("fs_overturning"))
    r.steps = [R.Ms(a)] + r.steps
    return r


def c_raft_uplift(a: Acc) -> CheckResult:
    rf = raft(a)
    us = R.uplift(a)
    r = stab.global_uplift(us.value, raft_buoyant_weight(a, rf), a.v("fs_uplift"),
                           "Design uplift vs raft weight (buoyant below GWT)")
    r.steps.insert(0, us)
    if r.numeric_pass is False:
        r.corrective_actions = ["Increase raft thickness or projection"]
    return r


# ------------------------------------------------------------------ piles: shared
def pile_check(cid: str, name: str, demand: float, cap: float, case: str, steps: list[CalcStep],
               actions: list[str]) -> CheckResult:
    return CheckResult(cid, name, demand, cap, "<=", "kN", C.IS2911_PILE, case, steps=steps,
                       corrective_actions=[] if demand <= cap else actions)


def pile_cap(a: Acc, kind: str, transient: bool) -> tuple[float, CalcStep]:
    base = a.v({"comp": "pile_comp", "tension": "pile_tension", "lateral": "pile_lateral"}[kind])
    inc = a.v("pile_increase") if transient else 1.0
    if inc != 1.0 and not a.inp.values["pile_increase"].source.strip():
        raise ValueError("Pile capacity increase needs a documented source")
    return base * inc, CalcStep(f"Safe {kind} capacity per pile", "Q_safe", "geotech value x increase",
                                f"{base} x {inc}", base * inc, "kN", C.IS2911_PILE)


def c_pile_set(limit_keys: tuple[str, ...]) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        s = a.v("pile_settlement")
        lim = min(a.v(k) for k in limit_keys)
        return CheckResult("PILE-SET", "Pile head settlement at safe load (load test)", s, lim, "<=", "mm",
                           C.PROJECT_SPEC, "Operating",
                           steps=[CalcStep("Pile settlement", "s_p", "pile load test at safe load", f"{s}", s, "mm",
                                           C.IS2911_PILE,
                                           note="group settlement can exceed single-pile settlement: geotech to confirm")],
                           unverified_inputs=["pile group settlement: geotech confirmation"],
                           corrective_actions=[] if s <= lim else ["Longer or larger piles", "More piles"])
    return fn


# ------------------------------------------------------------------ piled ringwall
def ring_piles(a: Acc) -> pl.Layout:
    return pl.ring_layout(a.v("D"), int(a.v("n_piles")))


def ring_line(a: Acc, case: str) -> tuple[float, list[CalcStep]]:
    _, _, P, steps = R.strip_pressure(a, case)
    return P, steps


def c_ring_pile_comp(case: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        lay = ring_piles(a)
        P, steps = ring_line(a, case)
        D = a.v("D")
        N = P * math.pi * D / lay.n
        cap, cs = pile_cap(a, "comp", case == "seismic")
        steps += [CalcStep("Load on the most-loaded pile", "N_max", "P pi D / n", f"{P:.1f} x pi x {D} / {lay.n}",
                           N, "kN", C.STATICS), cs]
        return pile_check(f"PILE-COMP-{case.upper()}", f"Pile compression, {case}", N, cap, case.capitalize(), steps,
                          ["Increase the number of piles", "Larger / longer piles (new capacity from geotech)"])
    return fn


def c_ring_pile_tension(a: Acc) -> CheckResult:
    lay = ring_piles(a)
    D = a.v("D")
    rw = R.ringwall(a)
    wall = R.ring_total(a, rw, {"ringwall"}) / (math.pi * D)
    sr = R.shell_roof_kN(a) / (math.pi * D)
    out = []
    Av = a.v("Av")
    mrw = R.Mrw(a).value
    line_s = (sr + wall) * (1 - 0.4 * Av) - 1.273 * mrw / D ** 2
    cases = [("Seismic", line_s, f"({sr:.1f} + {wall:.1f})(1 - 0.4 Av) - 1.273 Mrw/D^2", True)]
    try:
        mw = R.wind_action(a, "moment").value
        line_w = sr + wall - a.v("design_pressure") * D / 4 - 1.273 * mw / D ** 2
        cases.append(("Wind (tank empty)", line_w, f"{sr:.1f} + {wall:.1f} - p D/4 - 1.273 Mw/D^2", True))
    except Missing:
        pass
    for case, line, form, tr in cases:
        T = max(0.0, -line * math.pi * D / lay.n)
        cap, cs = pile_cap(a, "tension", tr)
        out.append(pile_check("PILE-TENSION", "Pile tension (uplift)", T, cap, case,
                              [CalcStep("Minimum line load on the ring", "w_min", form, "", line, "kN/m", C.STATICS),
                               CalcStep("Tension on the most-loaded pile", "T", "max(0, -w_min pi D / n)",
                                        f"n = {lay.n}", T, "kN", C.STATICS), cs],
                              ["More piles", "Tension piles (capacity from geotech)", "Heavier ringwall"]))
    return _worst(out)


def c_pile_lateral(grid: bool) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        n = (raft_grid(a) if grid else ring_piles(a)).n
        out = []
        V = R.base_shear(a)
        cap, cs = pile_cap(a, "lateral", True)
        out.append(pile_check("PILE-LAT", "Pile lateral load", V.value / n, cap, "Seismic",
                              [V, CalcStep("Shear per pile", "H", "V / n", f"{V.value:.0f} / {n}", V.value / n, "kN",
                                           C.STATICS), cs], ["More piles", "Larger piles / raked piles"]))
        try:
            Vw = R.wind_action(a, "shear")
            out.append(pile_check("PILE-LAT", "Pile lateral load", Vw.value / n, cap, "Wind",
                                  [Vw, CalcStep("Shear per pile", "H", "V / n", f"{Vw.value:.0f} / {n}", Vw.value / n,
                                                "kN", C.STATICS), cs], ["More piles"]))
        except Missing:
            pass
        r = _worst(out)
        r.steps.append(CalcStep("Note", "-", "all base shear to piles", "pile lateral load = V / n", 0.0, "-", C.STATICS,
                                note="friction under the tank pad is ignored (conservative)"))
        return r
    return fn


def beam_section(a: Acc) -> dict:
    t, h = a.v("wall_t") * 1000, a.v("wall_h") * 1000
    c, sd = a.v("cover"), a.v("stirrup_dia")
    return {"b": t, "h": h, "d_bot": h - c - sd - a.v("beam_bot_dia") / 2,
            "d_top": h - c - sd - a.v("beam_top_dia") / 2}


def beam_load(a: Acc) -> tuple[float, str, list[CalcStep]]:
    best = None
    for case, lf_key in (("operating", "lf_static"), ("hydrotest", "lf_static"), ("seismic", "lf_seismic")):
        P, steps = ring_line(a, case)
        wu = a.v(lf_key) * P
        if best is None or wu > best[0]:
            best = (wu, case, steps + [CalcStep("Factored line load", "wu", "lf P", f"{a.v(lf_key)} x {P:.1f}",
                                                wu, "kN/m", C.IS456_LOADS)])
    return best


def c_beam_flex(where: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        lay = ring_piles(a)
        L = math.pi * a.v("D") / lay.n
        wu, case, steps = beam_load(a)
        Ms_, Mspan = pl.ring_beam(wu, L)
        M = Ms_ if where == "support" else Mspan
        sec = beam_section(a)
        d = sec["d_top"] if where == "support" else sec["d_bot"]
        nk, dk = ("beam_top_n", "beam_top_dia") if where == "support" else ("beam_bot_n", "beam_bot_dia")
        steps += [CalcStep("Span between piles (arc)", "L", "pi D / n", f"pi x {a.v('D')} / {lay.n}", L, "m", C.STATICS),
                  CalcStep("Design moment " + ("over piles (top)" if where == "support" else "mid-span (bottom)"), "Mu",
                           "wu L^2 / 12" if where == "support" else "wu L^2 / 24",
                           f"{wu:.1f} x {L:.3f}^2 / {12 if where == 'support' else 24}", M, "kNm", C.STATICS,
                           note="closed ring of equal spans: each span fixed-ended by symmetry; curvature torsion neglected")]
        if L * 1000 / sec["h"] < 2.5:
            steps.append(CalcStep("Span / depth", "L/D", "deep beam if < 2.5 (continuous)", f"{L * 1000:.0f} / {sec['h']:.0f}", L * 1000 / sec["h"], "-",
                                  C.STATICS, note="deep beam: lever arm per IS 456 29.2 to be confirmed by the engineer"))
        Mlim = ftg.mu_limit(a.v("fck"), a.v("fy"), sec["b"], d)
        cid = "RB-FLEX-SUPPORT" if where == "support" else "RB-FLEX-SPAN"
        name = "Ringwall beam top steel over piles" if where == "support" else "Ringwall beam bottom steel at mid-span"
        if M > Mlim:
            return CheckResult(cid, name + ": section depth", M, Mlim, "<=", "kNm", C.IS456_FLEX, case.capitalize(),
                               steps=steps, corrective_actions=["More piles (shorter span)", "Deeper / wider ringwall"])
        req = ftg.ast_required(M, a.v("fck"), a.v("fy"), sec["b"], d)
        mn = 0.85 * sec["b"] * d / a.v("fy")
        prov = a.v(nk) * math.pi * a.v(dk) ** 2 / 4
        steps += [CalcStep("Steel required", "Ast,req", "0.5 fck/fy [1 - sqrt(1 - 4.6 Mu/(fck b d^2))] b d",
                           f"b = {sec['b']:.0f}, d = {d:.0f}", req, "mm2", C.IS456_FLEX),
                  CalcStep("Minimum beam steel", "Ast,min", "0.85 b d / fy", f"0.85 x {sec['b']:.0f} x {d:.0f} / {a.v('fy')}", mn, "mm2",
                           C.IS456_FLEX),
                  CalcStep("Steel provided", "Ast,prov", "n pi phi^2 / 4", f"{a.v(nk):.0f} x pi x {a.v(dk)}^2/4", prov,
                           "mm2", C.STATICS)]
        need = max(req, mn)
        return CheckResult(cid, name, need, prov, "<=", "mm2", C.IS456_FLEX, case.capitalize(), steps=steps,
                           corrective_actions=[] if prov >= need else ["More bars", "Larger bars", "More piles"])
    return fn


def beam_shear(a: Acc) -> dict:
    lay = ring_piles(a)
    L = math.pi * a.v("D") / lay.n
    wu, case, steps = beam_load(a)
    sec = beam_section(a)
    d = sec["d_top"]
    x = max(L / 2 - a.v("pile_dia") / 2 - d / 1000, 0.0)
    Vu = wu * x
    tv = Vu * 1000 / (sec["b"] * d)
    pt = 100 * a.v("beam_top_n") * math.pi * a.v("beam_top_dia") ** 2 / 4 / (sec["b"] * d)
    tc = ftg.tau_c(pt, a.v("fck"))
    steps += [CalcStep("Shear at d from the pile face", "Vu", "wu (L/2 - dp/2 - d)", f"{wu:.1f} x {x:.3f}", Vu, "kN",
                       C.IS456_SHEAR_SECTION),
              CalcStep("Nominal shear stress", "tau_v", "Vu / (b d)", f"{Vu:.0f}e3 / ({sec['b']:.0f} x {d:.0f})", tv,
                       "MPa", C.IS456_SHEAR),
              CalcStep("Concrete shear strength", "tau_c", "IS 456 Table 19", f"pt = {pt:.3f}%", tc, "MPa", C.IS456_SHEAR)]
    return {"Vu": Vu, "tv": tv, "tc": tc, "d": d, "b": sec["b"], "case": case, "steps": steps}


def c_beam_shear(a: Acc) -> CheckResult:
    s = beam_shear(a)
    fy = a.v("fy")
    req = max((s["Vu"] * 1000 - s["tc"] * s["b"] * s["d"]) / (0.87 * fy * s["d"]), 0.4 * s["b"] / (0.87 * fy))
    prov = a.v("stirrup_legs") * math.pi * a.v("stirrup_dia") ** 2 / 4 / a.v("stirrup_spacing")
    steps = s["steps"] + [
        CalcStep("Stirrups required", "Asv/sv", "max((Vu - tau_c b d) / (0.87 fy d), 0.4 b / (0.87 fy))",
                 f"max(({s['Vu']:.0f}e3 - {s['tc']:.3f} x {s['b']:.0f} x {s['d']:.0f}) / (0.87 x {fy} x {s['d']:.0f}), "
                 f"0.4 x {s['b']:.0f} / (0.87 x {fy}))", req,
                 "mm2/mm", C.IS456_STIRRUPS),
        CalcStep("Stirrups provided", "Asv/sv", "legs pi phi^2 / 4 / s",
                 f"{a.v('stirrup_legs'):.0f} x pi x {a.v('stirrup_dia')}^2/4 / {a.v('stirrup_spacing')}", prov,
                 "mm2/mm", C.STATICS)]
    return CheckResult("RB-SHEAR", "Ringwall beam stirrups", req, prov, "<=", "mm2/mm", C.IS456_STIRRUPS,
                       s["case"].capitalize(), steps=steps,
                       corrective_actions=[] if prov >= req else ["Reduce stirrup spacing", "More legs / larger stirrups"])


def c_beam_shear_max(a: Acc) -> CheckResult:
    s = beam_shear(a)
    tm = pl.tau_c_max(a.v("fck"))
    return CheckResult("RB-SHEAR-MAX", "Ringwall beam shear stress limit", s["tv"], tm, "<=", "MPa", C.IS456_TAU_MAX,
                       s["case"].capitalize(), steps=s["steps"] + [
                           CalcStep("Maximum shear stress", "tau_c,max", "IS 456 Table 20", f"M{a.v('fck'):.0f}", tm,
                                    "MPa", C.IS456_TAU_MAX)],
                       corrective_actions=[] if s["tv"] <= tm else ["Wider / deeper ringwall", "More piles"])


def c_ring_uplift(a: Acc) -> CheckResult:
    rw = R.ringwall(a)
    lay = ring_piles(a)
    W = R.ring_total(a, rw, {"ringwall"}, buoyant=True)
    T = lay.n * a.v("pile_tension")
    us = R.uplift(a)
    r = stab.global_uplift(us.value, W + T, a.v("fs_uplift"), "Design uplift vs ringwall weight + pile tension")
    r.steps.insert(0, us)
    r.steps.insert(1, CalcStep("Resistance", "W + n T", "ringwall (buoyant) + piles in tension",
                               f"{W:.0f} + {lay.n} x {a.v('pile_tension')}", W + T, "kN", C.IS2911_PILE))
    return r


def c_ring_diff(a: Acc) -> CheckResult:
    s = R.settlement(a)
    sp = a.v("pile_settlement")
    d = s["centre"] - sp
    lim = a.v("limit_diff")
    return CheckResult("SET-DIFF", "Differential: tank centre on soil vs piled ringwall", d, lim, "<=", "mm",
                       C.PROJECT_SPEC, "Operating (long term)",
                       steps=[CalcStep("Centre settlement (soil)", "S_c", "immediate + consolidation", s["imm_method"],
                                       s["centre"], "mm", C.IS8009_CONS),
                              CalcStep("Ringwall settlement (piles)", "S_p", "pile load test", "", sp, "mm", C.IS2911_PILE),
                              CalcStep("Differential", "dS", "S_c - S_p", f"{s['centre']:.0f} - {sp:.0f}", d, "mm",
                                       C.STATICS)],
                       unverified_inputs=["settlement method: estimate pending geotech acceptance"],
                       corrective_actions=[] if d <= lim else
                       ["Ground improvement under the tank pad", "Piled raft (tank floor on piles too)"])


# ------------------------------------------------------------------ piled raft
def raft_grid(a: Acc) -> pl.Layout:
    rf = raft(a)
    return pl.grid_layout(rf["Dr"] / 2, a.v("pile_spacing"), a.v("pile_edge"))


def grid_loads(a: Acc, case: str) -> tuple[float, float, list[CalcStep]]:
    rf = raft(a)
    lay = raft_grid(a)
    Av = a.v("Av")
    if case in ("operating", "hydrotest"):
        W = Units.tonne_to_kN(a.v("operating_t" if case == "operating" else "hydrotest_t")) + rf["W"]
        M, mstep = 0.0, []
    elif case == "seismic":
        W = (Units.tonne_to_kN(a.v("operating_t")) + rf["W"]) * (1 - 0.4 * Av)
        ms = R.Ms(a)
        M, mstep = ms.value, [ms]
    else:  # wind, tank empty
        W = Units.tonne_to_kN(a.v("empty_t")) + rf["W"] - a.v("design_pressure") * math.pi * a.v("D") ** 2 / 4
        mw = R.wind_action(a, "moment")
        M, mstep = mw.value, [mw]
    nmax, nmin = pl.pile_loads(W, M, lay)
    steps = mstep + [CalcStep("Pile grid", "n", "square grid inside Dr/2 - edge",
                              f"s = {a.v('pile_spacing')} m, edge = {a.v('pile_edge')} m, sum x^2 = {lay.sum_x2:.0f} m2",
                              lay.n, "-", C.STATICS),
                     CalcStep("Vertical load (tank + raft)", "W", "W_tank + W_raft" + (" x (1 - 0.4 Av)" if case == "seismic" else ""),
                              f"{W - (rf['W'] * ((1 - 0.4 * Av) if case == 'seismic' else 1)):.0f} + "
                              f"{rf['W'] * ((1 - 0.4 * Av) if case == 'seismic' else 1):.0f}", W, "kN", C.STATICS),
                     CalcStep("Pile loads", "N", "W/n +/- M x_max / sum x^2",
                              f"{W:.0f}/{lay.n} +/- {M:.0f} x {lay.x_max:.2f} / {lay.sum_x2:.0f}", nmax, "kN", C.STATICS,
                              note=f"minimum {nmin:.0f} kN")]
    return nmax, nmin, steps


def c_grid_comp(case: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        nmax, _, steps = grid_loads(a, case)
        cap, cs = pile_cap(a, "comp", case == "seismic")
        return pile_check(f"PILE-COMP-{case.upper()}", f"Pile compression, {case}", nmax, cap, case.capitalize(),
                          steps + [cs], ["Reduce pile spacing (more piles)", "Larger / longer piles"])
    return fn


def c_grid_tension(a: Acc) -> CheckResult:
    out = []
    for case in ("seismic", "wind"):
        try:
            _, nmin, steps = grid_loads(a, case)
        except Missing:
            if case == "wind":
                continue
            raise
        T = max(0.0, -nmin)
        cap, cs = pile_cap(a, "tension", True)
        out.append(pile_check("PILE-TENSION", "Pile tension (uplift)", T, cap, "Seismic" if case == "seismic" else
                              "Wind (tank empty)", steps + [cs], ["Tension piles", "Thicker raft"]))
    return _worst(out)


def c_punch(a: Acc) -> CheckResult:
    rf = raft(a)
    dp = a.v("pile_dia") * 1000
    d = rf["t"] * 1000 - a.v("cover") - max(a.v("raft_bot_dia"), a.v("raft_top_dia"))
    if d <= 0:
        raise ValueError("Effective depth is not positive")
    if a.v("pile_edge") * 1000 < (dp + d) / 2:
        raise ValueError(f"Edge piles: the punching perimeter at d/2 crosses the raft edge (edge distance "
                         f"{a.v('pile_edge'):.2f} m < (dp + d)/2 = {(dp + d) / 2000:.2f} m). Increase the edge distance.")
    out = []
    for case, lf_key in (("operating", "lf_static"), ("hydrotest", "lf_static"), ("seismic", "lf_seismic")):
        nmax, _, steps = grid_loads(a, case)
        Vu = a.v(lf_key) * nmax
        b0, tv, tc = pl.punching(Vu, d, dp, a.v("fck"))
        out.append(CheckResult("RAFT-PUNCH", "Punching shear over the most-loaded pile", tv, tc, "<=", "MPa",
                               C.IS456_PUNCH, case.capitalize(), steps=steps + [
                                   CalcStep("Factored pile reaction", "Vu", "lf N_max", f"{a.v(lf_key)} x {nmax:.0f}",
                                            Vu, "kN", C.IS456_LOADS),
                                   CalcStep("Critical perimeter", "b0", "pi (dp + d)", f"pi x ({dp:.0f} + {d:.0f})", b0,
                                            "mm", C.IS456_PUNCH),
                                   CalcStep("Punching stress", "tau_v", "Vu / (b0 d)", f"{Vu:.0f}e3 / ({b0:.0f} x {d:.0f})", tv, "MPa",
                                            C.IS456_PUNCH),
                                   CalcStep("Permissible", "tau_c'", "ks 0.25 sqrt(fck), ks = 1",
                                            f"1 x 0.25 x sqrt({a.v('fck')})", tc, "MPa",
                                            C.IS456_PUNCH)],
                               corrective_actions=[] if tv <= tc else
                               ["Increase raft thickness", "Pile caps / drop panels", "Reduce pile spacing"]))
    return _worst(out)


def c_flat(face: str) -> Callable[[Acc], CheckResult]:
    def fn(a: Acc) -> CheckResult:
        rf = raft(a)
        out = []
        for case in ("operating", "hydrotest"):
            head = R.gw(a) * a.v("HL_hydro") if case == "hydrotest" else R.gammaL(a) * a.v("HL")
            w = head + R.Wf(a) / (math.pi * a.v("D") ** 2 / 4) + rf["t"] * rf["gc"]
            wu = a.v("lf_static") * w
            fs = pl.flat_slab_interior(wu, a.v("pile_spacing"), a.v("pile_dia"))
            M = fs.neg_cs if face == "top" else fs.pos_cs
            steps = [CalcStep("Factored uniform load", "wu", "lf (liquid + bottom + raft)", f"{a.v('lf_static')} x {w:.1f}",
                              wu, "kPa", C.IS456_LOADS),
                     CalcStep("Clear span", "Ln", "s - 0.886 dp, >= 0.65 s", f"{a.v('pile_spacing')} - {fs.c_eq:.3f}",
                              fs.Ln, "m", C.IS456_FS_M0),
                     CalcStep("Total panel moment", "M0", "wu s Ln^2 / 8", f"{wu:.1f} x {a.v('pile_spacing')} x {fs.Ln:.3f}^2 / 8",
                              fs.M0, "kNm", C.IS456_FS_M0),
                     CalcStep("Column-strip moment per metre " + ("(negative, top)" if face == "top" else "(positive, bottom)"),
                              "Mu", "0.75 x 0.65 M0 / (s/2)" if face == "top" else "0.60 x 0.35 M0 / (s/2)",
                              (f"0.75 x 0.65 x {fs.M0:.1f} / ({a.v('pile_spacing')}/2)" if face == "top" else
                               f"0.60 x 0.35 x {fs.M0:.1f} / ({a.v('pile_spacing')}/2)"), M,
                              "kNm/m", C.IS456_FS_DIST,
                              note="interior panel; panels under the shell line load need separate design")]
            dk, sk = ("raft_top_dia", "raft_top_spacing") if face == "top" else ("raft_bot_dia", "raft_bot_spacing")
            out.append(slab_flex("RAFT-FLAT-TOP" if face == "top" else "RAFT-FLAT-BOT",
                                 f"Piled raft {face} steel (flat slab)", M, rf["t"], a, dk, sk, case.capitalize(), steps,
                                 C.IS456_FS_DIST, face))
        return _worst(out)
    return fn


def c_grid_uplift(a: Acc) -> CheckResult:
    rf = raft(a)
    lay = raft_grid(a)
    W = raft_buoyant_weight(a, rf)
    T = lay.n * a.v("pile_tension")
    us = R.uplift(a)
    r = stab.global_uplift(us.value, W + T, a.v("fs_uplift"), "Design uplift vs raft weight + pile tension")
    r.steps.insert(0, us)
    return r


def c_other(a: Acc) -> CheckResult:
    note = a.inp.meta.method_notes.strip() or "no description given"
    return CheckResult("FOUNDATION", "Foundation design (engineer-defined method)", None, None, "<=", "", None, "-",
                       missing_inputs=[f"foundation checks for this method are for the engineer to define: {note}"])


# ------------------------------------------------------------------ plans
def plan_for(inp: DesignInput) -> Plan:
    m = inp.meta.method
    tank = [("SEIS-SLIDE", "Seismic sliding", R.c_slide), ("WIND-SLIDE", "Wind sliding, tank empty", R.c_wind_slide)]
    anch = R.anchor_plan(inp)
    ringwall_rc = [("RW-HOOP", "Ringwall hoop steel", R.c_hoop),
                   ("RW-TENSION", "Ringwall concrete direct tension", R.c_tension),
                   ("RW-VERT", "Ringwall minimum vertical steel", R.c_vert)]
    settle = [("SET-CENTRE", "Total settlement, centre", R.c_settle("centre")),
              ("SET-EDGE", "Total settlement, edge", R.c_settle("edge")),
              ("SET-DIFF", "Differential settlement", R.c_settle("diff"))]
    if m == "ringwall":
        return ([("BRG-SBC-SUPPORT", "Design SBC supported by IS 6403", R.c_sbc_support),
                 ("BRG-RW-OPERATING", "Ringwall bearing, operating", R.c_bearing_strip("operating", None)),
                 ("BRG-RW-HYDROTEST", "Ringwall bearing, hydrotest", R.c_bearing_strip("hydrotest", "hydro_bearing_increase")),
                 ("BRG-RW-SEISMIC", "Ringwall bearing, seismic", R.c_bearing_strip("seismic", "seismic_bearing_increase")),
                 ("BRG-PAD-OPERATING", "Tank pad bearing, operating", R.c_pad("operating")),
                 ("BRG-PAD-HYDROTEST", "Tank pad bearing, hydrotest", R.c_pad("hydrotest"))]
                + anch + tank + ringwall_rc +
                [("OVT-ANCH", "Overturning stability (E.6.2.3)", R.c_overturning),
                 ("UPL-GLOBAL", "Global uplift", R.c_uplift)] + settle)
    if m == "raft":
        return ([("BRG-SBC-SUPPORT", "Design SBC supported by IS 6403", c_raft_sbc),
                 ("RAFT-BRG-OPERATING", "Raft bearing, operating", c_raft_bearing("operating")),
                 ("RAFT-BRG-HYDROTEST", "Raft bearing, hydrotest", c_raft_bearing("hydrotest")),
                 ("RAFT-BRG-SEISMIC", "Raft bearing, seismic", c_raft_bearing("seismic")),
                 ("RAFT-ECC", "Raft in full contact, seismic", c_raft_ecc),
                 ("RAFT-FLEX-BOT", "Raft bottom steel", c_raft_flex("bottom")),
                 ("RAFT-FLEX-TOP", "Raft top steel", c_raft_flex("top")),
                 ("RAFT-SHEAR", "Raft shear at the shell", c_raft_shear)]
                + anch + tank +
                [("OVT-ANCH", "Overturning stability (E.6.2.3)", c_raft_overturning),
                 ("UPL-GLOBAL", "Global uplift", c_raft_uplift)] + settle)
    if m == "piled_ringwall":
        return ([("BRG-PAD-OPERATING", "Tank pad bearing, operating", R.c_pad("operating")),
                 ("BRG-PAD-HYDROTEST", "Tank pad bearing, hydrotest", R.c_pad("hydrotest")),
                 ("PILE-COMP-OPERATING", "Pile compression, operating", c_ring_pile_comp("operating")),
                 ("PILE-COMP-HYDROTEST", "Pile compression, hydrotest", c_ring_pile_comp("hydrotest")),
                 ("PILE-COMP-SEISMIC", "Pile compression, seismic", c_ring_pile_comp("seismic")),
                 ("PILE-TENSION", "Pile tension", c_ring_pile_tension),
                 ("PILE-LAT", "Pile lateral load", c_pile_lateral(False)),
                 ("RB-FLEX-SUPPORT", "Ringwall beam top steel over piles", c_beam_flex("support")),
                 ("RB-FLEX-SPAN", "Ringwall beam bottom steel", c_beam_flex("span")),
                 ("RB-SHEAR", "Ringwall beam stirrups", c_beam_shear),
                 ("RB-SHEAR-MAX", "Ringwall beam shear stress limit", c_beam_shear_max)]
                + anch + tank + ringwall_rc +
                [("UPL-GLOBAL", "Global uplift", c_ring_uplift),
                 ("SET-CENTRE", "Total settlement, centre (tank pad on soil)", R.c_settle("centre")),
                 ("PILE-SET", "Pile settlement", c_pile_set(("limit_edge",))),
                 ("SET-DIFF", "Differential settlement", c_ring_diff)])
    if m == "piled_raft":
        return ([("PILE-COMP-OPERATING", "Pile compression, operating", c_grid_comp("operating")),
                 ("PILE-COMP-HYDROTEST", "Pile compression, hydrotest", c_grid_comp("hydrotest")),
                 ("PILE-COMP-SEISMIC", "Pile compression, seismic", c_grid_comp("seismic")),
                 ("PILE-TENSION", "Pile tension", c_grid_tension),
                 ("PILE-LAT", "Pile lateral load", c_pile_lateral(True)),
                 ("RAFT-PUNCH", "Punching over piles", c_punch),
                 ("RAFT-FLAT-TOP", "Piled raft top steel", c_flat("top")),
                 ("RAFT-FLAT-BOT", "Piled raft bottom steel", c_flat("bottom"))]
                + anch + tank +
                [("UPL-GLOBAL", "Global uplift", c_grid_uplift),
                 ("PILE-SET", "Pile settlement", c_pile_set(("limit_centre", "limit_edge")))])
    if m == "other":
        # anchor concrete capacity depends on the foundation, so only the steel checks run
        steel = [x for x in anch if x[0] not in ("ANCH-CONC", "ANCH-PULL")]
        return steel + tank + [("FOUNDATION", "Foundation design (engineer-defined)", c_other)]
    raise ValueError(f"unknown method {m}")


# ------------------------------------------------------------------ quantities
def method_quantities(a: Acc) -> dict:
    m = a.inp.meta.method
    try:
        if m == "other":
            return {"lines": [], "missing": ["no automatic quantities for an engineer-defined method"]}
        q = qty.Quantities()
        lap = 1 + a.v("lap_percent") / 100
        c = a.v("cover") / 1000
        pcc_t, off, ws = a.v("pcc_t"), a.v("pcc_offset"), a.v("work_space")
        if m in ("raft", "piled_raft"):
            rf = raft(a)
            Dr, t, Df = rf["Dr"], rf["t"], rf["Df"]
            V = rf["A"] * t
            q.add("RCC raft", V, "m3", f"pi x {Dr:.2f}^2 / 4 x {t}")
            q.add("RCC total", V, "m3", "raft")
            V_pcc = math.pi * (Dr + 2 * off) ** 2 / 4 * pcc_t
            q.add("PCC below footing", V_pcc, "m3", f"pi ({Dr:.2f} + 2 x {off})^2 / 4 x {pcc_t}")
            V_exc = math.pi * (Dr + 2 * off + 2 * ws) ** 2 / 4 * (Df + pcc_t)
            q.add("Excavation", V_exc, "m3", f"pi ({Dr:.2f} + 2 x {off} + 2 x {ws})^2 / 4 x ({Df} + {pcc_t})")
            below = rf["A"] * min(t, Df)
            q.add("Backfill to FGL", max(V_exc - V_pcc - below, 0.0), "m3", "excavation - PCC - raft below FGL")
            for dk, sk in (("raft_bot_dia", "raft_bot_spacing"), ("raft_top_dia", "raft_top_spacing")):
                dia, s = a.v(dk), a.v(sk) / 1000
                # two directions: bar length per m2 = 2 / s
                q.steel(dia, rf["A"] * 2 / s * lap)
            V_rcc = V
        else:  # piled ringwall
            rw = R.ringwall(a)
            D, t, hw, Df = a.v("D"), rw["t"], a.v("wall_h"), rw["Df"]
            L = math.pi * D
            V = t * hw * L
            q.add("RCC ringwall", V, "m3", f"{t} x {hw} x pi x {D}")
            q.add("RCC total", V, "m3", "ringwall")
            V_pcc = (t + 2 * off) * pcc_t * L
            q.add("PCC below footing", V_pcc, "m3", "below ringwall")
            V_exc = (t + 2 * off + 2 * ws) * (Df + pcc_t) * L
            q.add("Excavation", V_exc, "m3", "ring trench")
            q.add("Backfill to FGL", max(V_exc - V_pcc - t * min(hw, Df) * L, 0.0), "m3", "excavation - PCC - wall below FGL")
            q.steel(a.v("beam_bot_dia"), a.v("beam_bot_n") * L * lap)
            q.steel(a.v("beam_top_dia"), a.v("beam_top_n") * L * lap)
            q.steel(a.v("hoop_bar_dia"), a.v("hoop_bar_count") * L * lap)
            q.steel(a.v("vert_bar_dia"), 2 * L / (a.v("vert_spacing") / 1000) * (hw - 2 * c))
            link = a.v("stirrup_legs") / 2 * 2 * ((t - 2 * c) + (hw - 2 * c))
            q.steel(a.v("stirrup_dia"), L / (a.v("stirrup_spacing") / 1000) * link)
            V_rcc = V
        n = raft_grid(a).n if m == "piled_raft" else (int(a.v("n_piles")) if m == "piled_ringwall" else 0)
        if n:
            Lp = a.v("pile_length")
            q.add("Piles", n * Lp, "m", f"{n} piles x {Lp} m, dia {a.v('pile_dia')} m")
        total = sum(q.steel_kg_by_dia.values())
        for d in sorted(q.steel_kg_by_dia):
            q.add(f"Reinforcement T{d:.0f}", q.steel_kg_by_dia[d] / 1000.0, "t", "bar length x 7850 kg/m3")
        q.add("Reinforcement total", total / 1000.0, "t", f"{total / V_rcc:.0f} kg/m3 of RCC (piles excluded)")
    except Missing as e:
        return {"lines": [], "missing": e.keys}
    except (ValueError, ArithmeticError, TypeError, KeyError) as e:
        return {"lines": [], "missing": [f"error: {e}"]}
    return {"lines": q.lines, "missing": [], "unverified_inputs": a.unverified}
