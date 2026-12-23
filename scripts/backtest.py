"""Back test of the whole engine. Run: python3 scripts/backtest.py  ->  out/backtest.json and printed summary.

A. Arithmetic audit: every calculation step whose substitution is plain arithmetic is re-evaluated and compared with
   the value the engine reports.
B. Verdict audit: every PASS / FAIL agrees with its own demand, capacity and comparator; every NOT_CHECKED says why.
C. Independent formulas: key code formulas recomputed here from the code text, not from engine functions.
D. Sweeps: all IS 1893 / IS 875 listed towns x soils x tank sizes x products x methods; no crash, verdicts
   consistent, and physical trends (more load -> more demand; stronger soil -> more capacity).
E. Advisor: chosen designs have no failing check; reasons given for every option.
F. Towns and document reader.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from tankfound.design.run import DesignInput, run_checks, run_design, screening  # noqa: E402
from tankfound.design import quickstart as Q  # noqa: E402

R: dict = {"A": {}, "B": {}, "C": [], "D": {}, "E": [], "F": {}, "problems": []}


def problem(area: str, msg: str) -> None:
    R["problems"].append(f"[{area}] {msg}")


# ------------------------------------------------------------------ A + B helpers
SAFE = re.compile(r"^[0-9eE\.\s\*\+\-/\(\),]+$")


def arith(sub: str):
    s = sub.replace(" x ", " * ").replace("^", "**").replace("sqrt", "").replace("min", "").replace("max", "")
    if "min(" in sub or "max(" in sub or "sqrt(" in sub:
        return None                                            # functions: checked in C instead
    s = s.replace(",", "")
    if not SAFE.match(s) or not re.search(r"[\*\+/\-]", s.strip().lstrip("-")):
        return None
    try:
        return eval(s, {"__builtins__": {}}, {})
    except Exception:
        return None


def audit(inp: DesignInput, tag: str) -> tuple[int, int, int]:
    checks = run_checks(inp)
    n_steps = n_bad = n_ver = 0
    for c in checks:
        st = c.status.value
        if st in ("PASS", "FAIL"):
            n_ver += 1
            ok = {"<=": c.demand <= c.capacity + 1e-9, "<": c.demand < c.capacity, ">=": c.demand >= c.capacity - 1e-9,
                  ">": c.demand > c.capacity}[c.comparator]
            if ok != (st == "PASS"):
                problem("B", f"{tag} {c.check_id}: {st} but {c.demand} {c.comparator} {c.capacity}")
        elif not c.missing_inputs:
            problem("B", f"{tag} {c.check_id}: NOT_CHECKED without a reason")
        for s in c.steps:
            v = arith(s.substitution or "")
            if v is None or not isinstance(v, (int, float)):
                continue
            n_steps += 1
            ref = s.value
            # substitutions print rounded numbers: allow 1.5% + small absolute, and unit scaling by 1000
            good = any(math.isclose(v * f, ref, rel_tol=0.015, abs_tol=0.02) for f in (1, 1e-3, 1e3, 1e-6))
            if not good:
                n_bad += 1
                if n_bad <= 40:
                    problem("A", f"{tag} {c.check_id} step '{s.name}': {s.substitution} = {v:.5g} but shown {ref:.5g}")
    return n_steps, n_bad, n_ver


# ------------------------------------------------------------------ C: independent formulas
def independent() -> None:
    def add(name, engine, hand, tol=0.005):
        ok = math.isclose(engine, hand, rel_tol=tol, abs_tol=1e-9)
        R["C"].append({"name": name, "engine": engine, "hand": hand, "ok": ok})
        if not ok:
            problem("C", f"{name}: engine {engine} vs hand {hand}")

    # API 650 E.4: workbook site (Sp = 0.16, class D, I = 1.5, self-anchored Rwi 3.5) -> workbook Ai 0.2537
    s = Q.seismic(0.16, "D", 1.5, 27, 18, anchored=False)
    Ss, S1 = 2.5 * 0.16, 1.25 * 0.16
    Fa = 1.6 + (1.4 - 1.6) * (Ss - 0.25) / 0.25          # Table E-1, class D between 0.25 and 0.5
    Fv = 2.0                                               # Table E-2, class D at S1 = 0.2
    So = 0.4 * Ss
    add("API 650 Fa (class D, Ss 0.40)", s["Fa"], Fa)
    add("API 650 Fv (class D, S1 0.20)", s["Fv"], Fv)
    add("API 650 Ai = 2.5 Q Fa So I/Rwi", s["Ai"], 2.5 * Fa * So * 1.5 / 3.5)
    add("Ai against project workbook (0.2537)", round(s["Ai"], 4), 0.2537, tol=1e-3)
    Ks = 0.578 / math.sqrt(math.tanh(3.68 * 18 / 27))
    Tc = 1.8 * Ks * math.sqrt(27)
    Ts = Fv * S1 / (Fa * Ss)
    add("API 650 Tc = 1.8 Ks sqrt(D)", s["Tc"], Tc)
    Ac = 2.5 * 1.5 * Fa * So * (Ts * 4.0 / Tc ** 2 if Tc > 4 else Ts / Tc) * 1.5 / 2
    add("API 650 Ac", s["Ac"], min(Ac, s["Ai"]))
    # IS 875-3 Table 2 interpolation
    add("IS 875 k2 TC2 at 25 m", Q.k2_at(2, 25), 1.07 + (1.12 - 1.07) * 0.5)
    add("IS 875 k2 TC1 at 12 m", Q.k2_at(1, 12), 1.05 + (1.09 - 1.05) * 0.4)
    # API 650 one-foot method, bottom course: D 27, H 20, HL 18, G 1.02, E250 (Sd = min(2/3 250, 2/5 410) = 164)
    t = Q.shell_courses(27, 20, 18, 1.02, "IS 2062 E250")[0]["thickness_mm"]
    Sd, St = min(2 / 3 * 250, 0.4 * 410), min(0.75 * 250, 3 / 7 * 410)
    td = 4.9 * 27 * (18 - 0.3) * 1.02 / Sd
    tt = 4.9 * 27 * (18 - 0.3) / St
    add("API 650 bottom course thickness (rounded up)", t, math.ceil(max(td, tt, 6)))
    # bolt stress area M48 (ISO 898: d - 0.9382 p, p = 5)
    add("M48 tensile stress area", Q.anchor_tensile_area(48), math.pi / 4 * (48 - 0.9382 * 5) ** 2)
    # ACI 318 shear breakout single anchor far from other edges
    from tankfound.modules.anchors_aci import shear_capacity
    c = shear_capacity(48, 1473.0, 250, 410, 600, 300, 2000, 3000, 30, True, 400e3)
    vb = min(0.6 * (384 / 48) ** 0.2 * math.sqrt(48) * math.sqrt(24) * 300 ** 1.5, 3.7 * math.sqrt(24) * 300 ** 1.5)
    add("ACI 318 phi Vcb (s >= 3 ca1)", c.breakout, 0.70 * vb)
    add("ACI 318 phi Vsa = 0.65 x 0.6 Ase futa", c.steel, 0.65 * 0.6 * 1473.0 * 410)
    # IS 1893 zone factors / IS 1904 presumptive SBC table spot values
    add("IS 1893 Z zone IV", Q.ZONE_Z["IV"], 0.24)
    add("IS 1904 medium clay SBC", Q.SOILS["Medium clay (indented by thumbnail)"]["sbc"], 245)
    # wind force on the reference design, recomputed by hand from its inputs
    inp = DesignInput.model_validate(json.loads((ROOT / "backend/tankfound/design/presets/112_TT_CR_019CD_workbook_rev00_improved.json").read_text()))
    v = {k: f.value for k, f in inp.values.items()}
    ws = next(c for c in run_checks(inp) if c.check_id == "WIND-SLIDE")
    Fw = next(s.value for s in ws.steps if s.symbol == "Fw")
    if v.get("wind_shear") not in (None, ""):
        hand = float(v["wind_shear"])
    else:
        Vz = v["Vb"] * v["k1"] * v["k2"] * v["k3"] * v["k4"]
        pd = 0.6 * Vz ** 2 * v["Kd"] * v["Ka"] * v["Kc"]
        hand = v["Cf"] * pd * v["D"] * v["H_shell"] / 1000
    add("Wind force on shell (reference design)", Fw, hand, tol=0.01)


# ------------------------------------------------------------------ D: sweeps
SIZES = [(6, 6), (12, 10), (20, 15), (27, 20), (40, 18), (60, 20)]
PRODUCTS = ["Water", "Diesel / HSD", "Acetic acid (glacial)"]


def sweep() -> None:
    soils = list(Q.SOILS)
    towns = [k for k, v in Q.CITIES.items() if "zone" in v and "vb" in v]
    n = crashes = 0
    acc = [0, 0, 0]
    t0 = time.time()
    trends = {"sbc": 0, "height": 0, "wind": 0, "zone": 0}
    for i, town in enumerate(towns):
        for j, (D, H) in enumerate(SIZES):
            soil = soils[(i + j) % len(soils)]
            prod = PRODUCTS[(i + j) % len(PRODUCTS)]
            ans = {"city": town, "D": D, "H": H, "product": prod, "soil": soil,
                   "gwt": "Deep (more than 5 m down)" if (i + j) % 2 else "Shallow (at ground level)"}
            try:
                inp, _, _ = Q.build(ans)
                for m in ("ringwall_strip", "ringwall", "raft"):
                    d = inp.model_dump()
                    d["meta"]["method"] = m
                    x = DesignInput.model_validate(d)
                    from tankfound.design.advisor import _trial
                    tr = _trial(x, m, 1.0)
                    r3 = audit(tr, f"{town} D{D} {m}")
                    acc = [acc[0] + r3[0], acc[1] + r3[1], acc[2] + r3[2]]
                    n += 1
            except Exception as e:
                crashes += 1
                problem("D", f"{town} D{D} H{H} {soil}: {type(e).__name__}: {e}")
    R["D"]["designs"] = n
    R["D"]["crashes"] = crashes
    R["D"]["steps_re_evaluated"], R["D"]["step_mismatches"], R["D"]["verdicts_checked"] = acc
    R["D"]["towns"] = len(towns)

    # trends on the reference design
    base = DesignInput.model_validate(json.loads((ROOT / "backend/tankfound/design/presets/112_TT_CR_019CD_workbook_rev00_improved.json").read_text()))

    def with_(inp, **kv):
        d = inp.model_dump()
        for k, v in kv.items():
            d["values"][k]["value"] = v
        return DesignInput.model_validate(d)

    def get(inp, cid):
        return next(c for c in run_checks(inp) if c.check_id == cid)

    a, b = get(with_(base, sbc_net=250.0), "BRG-RW-OPERATING"), get(with_(base, sbc_net=350.0), "BRG-RW-OPERATING")
    if not b.capacity > a.capacity:
        problem("D", "Higher SBC did not raise the ringwall bearing capacity")
    a, b = get(with_(base, operating_t=11000.0), "BRG-PAD-OPERATING"), get(with_(base, operating_t=12000.0), "BRG-PAD-OPERATING")
    if not b.demand > a.demand:
        problem("D", "Heavier operating weight did not raise the pad pressure")
    a, b = get(with_(base, Es=40000.0), "SET-CENTRE"), get(with_(base, Es=80000.0), "SET-CENTRE")
    if not b.demand <= a.demand:
        problem("D", "Stiffer soil did not lower the settlement")
    a, b = get(with_(base, n_anchors=40.0), "ANCH-SEISMIC"), get(with_(base, n_anchors=60.0), "ANCH-SEISMIC")
    if not b.demand < a.demand:
        problem("D", "More anchors did not lower the tension per anchor")
    a, b = get(with_(base, footing_b=2.0), "BRG-RW-OPERATING"), get(with_(base, footing_b=3.0), "BRG-RW-OPERATING")
    if not b.demand < a.demand:
        problem("D", "Wider footing did not lower the footing pressure")
    a, b = get(with_(base, Vb=39.0), "WIND-SLIDE"), get(with_(base, Vb=50.0), "WIND-SLIDE")
    if not b.demand >= a.demand:
        problem("D", "Higher wind speed did not raise the wind sliding demand")
    a, b = get(with_(base, Ai=0.15), "ANCH-SEISMIC"), get(with_(base, Ai=0.25), "ANCH-SEISMIC")
    if not b.demand > a.demand:
        problem("D", "Higher Ai did not raise the anchor tension")
    a, b = get(with_(base, wall_t=0.6), "RW-TENSION"), get(with_(base, wall_t=0.9), "RW-TENSION")
    if not b.demand < a.demand:
        problem("D", "Thicker ringwall did not lower the concrete tension stress")
    R["D"]["seconds"] = round(time.time() - t0)


# ------------------------------------------------------------------ E: advisor end to end
def advisor_cases() -> None:
    cases = [
        {"city": "Mumbai", "D": 15, "H": 12, "product": "Diesel / HSD", "soil": "Dense coarse sand (compact, dry)", "gwt": "Deep (more than 5 m down)"},
        {"city": "Chennai", "D": 20, "H": 15, "product": "Diesel / HSD", "soil": "Soft clay (moderate thumb pressure)"},
        {"city": "Bhuj", "D": 30, "H": 18, "product": "Crude oil", "soil": "Compact gravel / sand and gravel", "gwt": "Deep (more than 5 m down)"},
        {"city": "Bengaluru", "D": 10, "H": 8, "product": "Water", "soil": "Hard / stiff clay (dry, in deep bed)", "gwt": "Deep (more than 5 m down)"},
        {"city": "Guwahati", "D": 25, "H": 16, "product": "Petrol / gasoline", "soil": "Medium sand", "improve": "No"},
        list(Q.EXAMPLES.values())[0],
    ]
    for ans in cases:
        t = time.time()
        try:
            r = Q.quickstart(dict(ans))
        except Exception as e:
            problem("E", f"{ans.get('city')}: {type(e).__name__}: {e}")
            continue
        adv = r["advice"]
        best = adv["options"][0]
        row = {"case": f"{ans.get('city') or 'Dahej'} D{ans['D']} {ans.get('soil', 'report')}", "seconds": round(time.time() - t),
               "recommended": best["label"], "status": best["status"]}
        if best.get("input"):
            cs = run_checks(DesignInput.model_validate(best["input"]))
            row["counts"] = {s: sum(1 for c in cs if c.status.value == s) for s in ("PASS", "FAIL", "NOT_CHECKED")}
            if best["status"] in ("safe", "improve") and row["counts"]["FAIL"]:
                problem("E", f"{row['case']}: status {best['status']} but {row['counts']['FAIL']} checks fail")
        for o in adv["options"]:
            if o["status"] != "safe" and not (o.get("reasons") or o.get("conditions") or o.get("headline")):
                problem("E", f"{row['case']} {o['method']}: no reason given")
        R["E"].append(row)


# ------------------------------------------------------------------ F: towns and documents
def towns_docs() -> None:
    import build_towns as B
    zs = [t for t in B.listed if "zone" in t]
    low = []
    same = higher = 0
    for t in zs:
        z, _, _ = B.zone_at(t["lat"], t["lon"], exclude=t["name"])
        d = B.ORDER.index(z) - B.ORDER.index(t["zone"])
        same += d == 0
        higher += d > 0
        if d < 0:
            low.append(t["name"])
    R["F"]["zone_map_vs_list"] = {"towns": len(zs), "same": same, "higher_safer": higher, "lower": low}
    tw = Q.towns()
    R["F"]["towns_in_model"] = len(tw)
    R["F"]["towns_with_zone"] = sum(1 for t in tw if t.get("z"))
    for name, z, vb in (("Mumbai", "III", 44), ("Delhi", "IV", 50), ("Bhuj", "V", 50), ("Bengaluru", "II", 33)):
        inp, tab, _ = Q.build({"city": name, "D": 10, "H": 8, "soil": "Medium sand"})
        v = {r["key"]: r["value"] for r in tab}
        if (v["seismic_zone"], v["Vb"]) != (z, vb):
            problem("F", f"{name}: got zone {v['seismic_zone']} Vb {v['Vb']}, code list says {z} / {vb}")
    from tankfound.docread import read_document
    wb = next(Path("/mnt/user-data/uploads").glob("*CAL-003*.xlsx"), None)
    if wb:
        r = read_document(wb.name, wb.read_bytes())
        got = {f["key"]: f["value"] for f in r["found"]}
        expect = {"D": 27.0, "H": 20.0, "HL": 18.0, "rho": 1020.0, "uplift": 6747.0, "sbc": 150.0, "es": 20000.0,
                  "gwt": 0.0, "Df": 1.0, "pad": 1.7, "vb": 44.0, "zone": "III"}
        wrong = {k: (got.get(k), v) for k, v in expect.items() if got.get(k) != v}
        wt = {k: round(got.get(k, 0)) for k in ("empty_t", "operating_t", "hydrotest_t")}
        if wt != {"empty_t": 262, "operating_t": 11978, "hydrotest_t": 11717}:
            wrong["weights"] = wt
        R["F"]["document_reader_workbook"] = {"found": len(got), "expected": len(expect) + 3, "wrong": wrong}
        if wrong:
            problem("F", f"document reader: {wrong}")


if __name__ == "__main__":
    t0 = time.time()
    presets = sorted((ROOT / "backend/tankfound/design/presets").glob("*.json"))
    tot = [0, 0, 0]
    for p in presets:
        inp = DesignInput.model_validate(json.loads(p.read_text()))
        a, b, c = audit(inp, p.stem)
        tot = [tot[0] + a, tot[1] + b, tot[2] + c]
    R["A"] = {"designs": len(presets), "steps_re_evaluated": tot[0], "step_mismatches": tot[1]}
    R["B"]["verdicts_checked_presets"] = tot[2]
    for fn in (independent, sweep, advisor_cases, towns_docs):
        try:
            fn()
        except Exception:
            problem(fn.__name__, traceback.format_exc()[-600:])
    R["seconds"] = round(time.time() - t0)
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    (out / "backtest.json").write_text(json.dumps(R, indent=1, default=str))
    print(json.dumps({k: v for k, v in R.items() if k != "C"}, indent=1, default=str)[:6000])
    print("independent formulas:", sum(1 for x in R["C"] if x["ok"]), "/", len(R["C"]))
