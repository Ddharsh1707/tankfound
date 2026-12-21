"""Produce the completed design for tank 112-TT-CR-019C&D.

Usage:  python -m scripts.completed_design OUTPUT_DIR [GIT_SHA]

Steps
 1. Start from the example preset (review values + flagged assumptions).
 2. Show that a ringwall on the natural ground is infeasible (optimiser).
 3. Apply the ground-improvement performance targets (stone columns + preload),
    scan the improved-SBC target, pick the lowest that gives the cheapest ringwall.
 4. Optimise the ringwall (least cost) within the engineer's limits.
 5. Compare with a cracked-section hoop design (alternative basis).
 6. Save the completed design as a preset and write the PDF and Excel reports.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from tankfound.design.optimise import optimise
from tankfound.design.run import DesignInput, run_design
from tankfound.report.excel import build_workbook
from tankfound.report.pdf import build_report

ROOT = Path(__file__).resolve().parents[1]
PRESETS = ROOT / "tankfound" / "design" / "presets"
GI = "GROUND IMPROVEMENT PERFORMANCE TARGET - to be achieved by the specialist contractor and proven by tests"
LIMITS = {"footing_b": {"allowed": True, "max": 4.0}, "footing_D": {"allowed": True, "max": 1.0},
          "wall_t": {"allowed": True, "max": 1.0}, "n_anchors": {"allowed": True, "max": 96}}


def v(x, src):
    return {"value": x, "verified": False, "source": src}


def improved(base: dict, sbc: float) -> dict:
    d = copy.deepcopy(base)
    d["values"]["sbc_net"] = v(sbc, GI + " (plate load tests to IS 1888)")
    d["values"]["sbc_basis"] = v("improved", GI)
    for L in d["soil_layers"]["rows"]:
        if L["name"] == "Soft clay":
            L["name"] = "Soft clay, improved"
            L.update({"Es": 30000, "Cc": 0.055, "Cr": 0.01, "sigma_p": 270})
    d["soil_layers"]["source"] = (GI + ": soft clay treated by stone columns (composite Es >= 30 MPa, settlement "
                                  "improvement factor >= 2, so Cc and Cr halved) and preloaded with wick drains to an "
                                  "effective preconsolidation pressure >= 270 kPa. Review p8 base values; sand Es ASSUMED.")
    d["meta"]["limits"] = copy.deepcopy(LIMITS)
    return d


def main(out_dir: str, git_sha: str = "") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    base = json.loads((PRESETS / "112_TT_CR_019CD.json").read_text())
    base["meta"]["limits"] = copy.deepcopy(LIMITS)
    narrative = []

    nat = optimise(DesignInput(**base))
    narrative.append(f"Natural ground (net SBC {base['values']['sbc_net']['value']} kPa): {nat['explored']} geometries "
                     f"searched; none passes. Ground-governed failures: "
                     + ", ".join(g["check_id"] for g in nat.get("ground_failures", [])) + ".")

    scan = {}
    for sbc in (225, 250, 275, 300, 325):
        r = optimise(DesignInput(**improved(base, sbc)))
        scan[sbc] = r
        narrative.append(f"Improved ground, target net SBC {sbc} kPa: " +
                         (f"feasible, least cost INR {r['best_value']:,.0f}" if r["feasible"] else "no feasible ringwall"
                          " within the limits") + ".")
    feasible = {k: r for k, r in scan.items() if r["feasible"]}
    if not feasible:
        raise SystemExit("No feasible design in the scan")
    # lowest target whose ringwall cost is within 2% of the cheapest: less demanding ground improvement
    cheapest = min(r["best_value"] for r in feasible.values())
    sbc = min(k for k, r in feasible.items() if r["best_value"] <= cheapest * 1.02)
    best = feasible[sbc]
    narrative.append(f"Adopted ground-improvement target: net SBC {sbc} kPa (lowest target giving a ringwall within 2% "
                     f"of the cheapest found).")
    narrative.append(f"Optimiser: {best['explored']} geometries searched, {best['candidates']} passing candidates ranked "
                     f"by cost; every geometry was re-checked in full after sizing reinforcement and anchors.")

    cracked_in = copy.deepcopy(improved(base, sbc))
    cracked_in["values"]["rw_tension_basis"] = v("cracked (steel only)", "Alternative basis for comparison")
    alt = optimise(DesignInput(**cracked_in))
    alternatives = []
    if alt["feasible"] and alt["best_value"] >= best["best_value"] * 0.99:
        alternatives.append(
            "Alternative checked: a cracked-section hoop design (hoop steel carries all tension) gives the same "
            "least-cost ringwall, so the wall thickness is governed by bearing and uplift, not by the IS 3370 "
            "concrete tension limit. The adopted design keeps the IS 3370 uncracked basis.")
    elif alt["feasible"]:
        alt_ch = {k: x["to"] for k, x in alt["changes"].items() if k in ("wall_t", "footing_b", "footing_D")}
        alternatives.append(
            f"Alternative: if the project accepts a cracked-section hoop design for the ringwall (hoop steel carries all "
            f"tension, crack width checked to the project specification), the least-cost ringwall becomes {alt_ch} at "
            f"INR {alt['best_value']:,.0f}, a saving of {100 * (1 - alt['best_value'] / best['best_value']):.0f}% on the "
            f"foundation. The adopted design keeps the IS 3370 uncracked basis recommended in the review.")

    final = DesignInput(**best["input"])
    final.meta.revision = "B (completed design)"
    final.meta.method_notes = (
        "Ringwall with strip footing on improved ground. Ground improvement (stone columns + preloading with wick "
        "drains) to the performance targets in section 6. Ringwall sized by the least-cost optimiser within: footing "
        "width <= 4.0 m, footing thickness <= 1.0 m, wall thickness <= 1.0 m, anchors <= 96. Concrete direct tension "
        "per IS 3370 (uncracked).")
    (PRESETS / "112_TT_CR_019CD_completed.json").write_text(json.dumps(final.model_dump(), indent=1))

    opt_record = {"objective": best["objective"], "changes": best["changes"], "ranking": best["ranking"],
                  "narrative": narrative, "alternatives": alternatives}
    scenario = [
        "Ground improvement is part of this design: the natural ground cannot carry the tank (section 21).",
        f"Ground-improvement performance targets: net allowable bearing {sbc} kPa under the tank pad and ringwall; "
        "soft clay (3.5 m) treated by stone columns to a composite Es >= 30 MPa with a settlement improvement factor "
        ">= 2, and preloaded with wick drains to >= 270 kPa effective preconsolidation before tank erection; "
        "to be proven by plate load tests (IS 1888) and settlement monitoring of the preload.",
        "Values marked GROUND IMPROVEMENT PERFORMANCE TARGET are requirements on the improved ground, not measured data.",
    ]
    pdf = build_report(final, opt_record, scenario, git_sha, " (completed design)")
    (out / "112-TT-CR-019CD_foundation_calculation_RevB.pdf").write_bytes(pdf)
    (out / "112-TT-CR-019CD_foundation_calculation_RevB.xlsx").write_bytes(build_workbook(final))
    res = run_design(final)
    summary = {
        "sbc_target": sbc, "cost_inr": best["best_value"], "changes": best["changes"],
        "counts": res["summary"]["counts"],
        "checks": [(c["check_id"], c["status"], c["demand"], c["capacity"], c["unit"]) for c in res["checks"]],
        "quantities": res["quantities"]["lines"], "alternatives": alternatives, "narrative": narrative,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: summary[k] for k in ("sbc_target", "cost_inr", "counts")}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")
