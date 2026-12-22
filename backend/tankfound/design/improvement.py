"""Ground improvement guide: what to do to reach the targets found by the advisor.

Targets (net SBC, settlement improvement factor, settlement limits) come from the engine. The methods and steps are
the usual practice described in IS 15284 (Part 1):2003 stone columns, IS 15284 (Part 2):2004 preconsolidation
using vertical drains, IS 1888 plate load test, IS 1892 site investigation and API 653 Annex B settlement evaluation.
The contractor designs the treatment; this guide sets what it must achieve and how it is proven."""
from __future__ import annotations

from typing import Any, Optional

from .run import DesignInput


def _v(inp: DesignInput, k: str):
    fv = inp.values.get(k)
    return None if fv is None else fv.value


def guide(inp: DesignInput, improvement: dict[str, Any]) -> dict[str, Any]:
    sbc_now = None
    sbc = improvement.get("sbc_net")
    n = improvement.get("settlement_factor")
    rows = inp.soil_layers.rows or []
    soft = any(str(r.get("compressible", "0")).strip().lower() in ("1", "true", "yes", "y") for r in rows)
    kind = str(_v(inp, "soil_type") or "")
    unknown = not kind and not rows
    soft = soft or "soft" in kind or "clay" in kind or unknown
    sandy = "sand" in kind or "gravel" in kind or unknown
    gwt = _v(inp, "gwt_depth")

    sbc_now = _v(inp, "sbc_net")
    targets = ([f"Net safe bearing capacity of at least {sbc:.0f} kPa under the tank and the ringwall footing"]
               if sbc_now is None or sbc > float(sbc_now) + 1e-6 else
               [f"Keep the net safe bearing capacity of {sbc:.0f} kPa (already enough)"])
    if n and n > 1:
        targets.append(f"Settlement improvement factor of at least {n:g} in the treated soil: the treated ground must be "
                       f"{n:g} times stiffer and {n:g} times less compressible than now")
    targets.append(f"Settlement within {improvement['settlement_centre']:.0f} mm at the centre, "
                   f"{improvement['settlement_edge']:.0f} mm at the edge and {improvement['settlement_diff']:.0f} mm "
                   "differential (tender limits)")

    methods = []
    if soft:
        methods.append({"name": "Preloading with prefabricated vertical drains (wick drains)",
                        "code": "IS 15284 (Part 2)",
                        "what": "Place a surcharge of earth over the tank area with vertical drains in the clay, and leave "
                                "it until the clay has consolidated. Most of the settlement then happens before the tank is "
                                "built.",
                        "when": "Soft or compressible clay; needs time (months) for the clay to consolidate."})
        methods.append({"name": "Stone columns (granular piles)", "code": "IS 15284 (Part 1)",
                        "what": "Columns of compacted stone in a grid through the weak layer. They carry part of the load, "
                                "stiffen the ground and drain the clay so it consolidates faster.",
                        "when": "Raises bearing capacity and stiffness; combined with preloading when the "
                                "settlement factor needed is high."})
    if sandy:
        methods.append({"name": "Vibro-compaction or stone columns in sand", "code": "IS 15284 (Part 1)",
                        "what": "Densify loose sand with a vibrating probe, adding stone where needed.",
                        "when": "Loose to medium sand; also reduces liquefaction risk in seismic zones."})
    methods.append({"name": "Excavate and replace with compacted granular fill",
                    "code": "IS 2720 (compaction tests)",
                    "what": "Remove the weak soil under the tank and ringwall and rebuild it in compacted layers.",
                    "when": "Only when the weak soil is shallow (a few metres)."})

    steps = [
        ("Confirm the soil", "Boreholes inside the tank footprint (IS 1892) with consolidation tests on the clay "
         "(compression index, void ratio, rate of consolidation) so the contractor can design the treatment."),
        ("Give the contractor a performance specification", "Send the targets above, the tank loads and the foundation "
         "drawing. The contractor chooses and designs the method and guarantees the targets."),
        ("Treat the whole footprint", "Treat under the full tank and ringwall footing and beyond the outer edge, as the "
         "contractor's design requires; the drawing shows the minimum zone."),
        ("Trial area first", "Build a trial section and test it before treating the full area."),
        ("Prove the bearing capacity", f"Plate load tests (IS 1888) on the treated ground"
         + (" and column load tests (IS 15284 Part 1)" if soft or sandy else "") + f": the net SBC must reach {sbc:.0f} kPa."),
        ("Monitor settlement", "Settlement plates and piezometers during preloading; remove the surcharge only when the "
         "measured settlement shows the target consolidation is reached."),
        ("Build the ringwall", "Only after the test results meet the targets."),
        ("Hydrotest slowly", "Fill the tank in stages during the hydrotest and survey the shell settlement at each stage; "
         "evaluate it with API 653 Annex B before going to the next stage."),
    ]
    if gwt is not None and float(gwt) <= 0.5:
        steps.insert(3, ("Plan for high groundwater", "The water table is at or near ground level: allow for dewatering "
                         "during excavation and drainage under the surcharge."))
    return {"targets": targets, "methods": methods, "steps": [{"title": t, "text": x} for t, x in steps]}


def guide_for(option: dict) -> Optional[dict]:
    if option.get("status") != "improve" or not option.get("improvement") or not option.get("input"):
        return None
    return guide(DesignInput.model_validate(option["input"]), option["improvement"])
