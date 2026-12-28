"""Ground improvement guide: what to do to reach the targets found by the advisor.

Targets (net SBC, settlement improvement factor, settlement limits) come from the engine. The methods and steps are
the usual practice described in IS 15284 (Part 1):2003 stone columns, IS 15284 (Part 2):2004 preconsolidation
using vertical drains, IS 1888 plate load test, IS 1892 site investigation and API 653 Annex B settlement evaluation.
The contractor designs the treatment; this guide sets what it must achieve and how it is proven."""
from __future__ import annotations

import math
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

    sbc_now = improvement.get("sbc_now")          # the present ground; the input already carries the target
    targets = ([f"Raise the net safe bearing capacity from {float(sbc_now):.0f} kPa now to at least {sbc:.0f} kPa "
                f"(+{sbc - float(sbc_now):.0f} kPa) under the tank and the foundation"]
               if sbc_now is not None and sbc > float(sbc_now) + 1e-6 else
               [f"Net safe bearing capacity of at least {sbc:.0f} kPa under the tank and the foundation"]
               if sbc_now is None else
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
    out = {"targets": targets, "methods": methods, "steps": [{"title": t, "text": x} for t, x in steps]}
    try:
        out.update(measurements(inp, improvement, methods))
        z = out.get("zone")
        if z:
            for st in out["steps"]:
                if st["title"] == "Treat the whole footprint":
                    st["text"] = (f"Treat at least a {z['diameter']:.2f} m diameter circle ({z['area']:.1f} m²) centred on the "
                                  f"tank, from {z['top_level']:+.3f} m down to {z['bottom_level']:+.3f} m ({z['thickness']:.2f} m "
                                  f"thick, {z['volume']:,.0f} m³): {z['beyond_edge']:.2f} m beyond the "
                                  f"{z['outer_foundation_diameter']:.2f} m outer edge of the foundation. Extend it if the "
                                  "contractor's design needs more.")
                elif st["title"] == "Prove the bearing capacity":
                    st["text"] += f" Test at the top of the treated zone ({z['top_level']:+.3f} m)."
    except Exception as e:                       # the guide still shows targets and steps
        out["measure_error"] = str(e)
    return out


def _num(x) -> Optional[float]:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def natural(inp: DesignInput, improvement: dict[str, Any]) -> DesignInput:
    """The same design on the present (untreated) ground: the improvement targets taken off again."""
    n = float(improvement.get("settlement_factor") or 1.0)
    d = inp.model_dump()
    rows = []
    for r in d["soil_layers"].get("rows") or []:
        r = dict(r)
        for k in ("Cc", "Cr"):
            if _num(r.get(k)) is not None:
                r[k] = _num(r[k]) * n
        if _num(r.get("Es")) is not None:
            r["Es"] = _num(r["Es"]) / n
        rows.append(r)
    d["soil_layers"]["rows"] = rows
    es = _num((d["values"].get("Es") or {}).get("value"))
    if es is not None:
        d["values"]["Es"]["value"] = es / n
    if improvement.get("sbc_now") is not None:
        d["values"]["sbc_net"] = {"value": float(improvement["sbc_now"]), "verified": False, "source": "present ground"}
    d["values"]["sbc_basis"] = {"value": "natural", "verified": False, "source": "present ground"}
    return DesignInput.model_validate(d)


ROWS = [("BRG-RW-OPERATING", "Pressure under the ringwall footing, operating"),
        ("BRG-RW-HYDROTEST", "Pressure under the ringwall footing, hydrotest"),
        ("BRG-RW-SEISMIC", "Pressure under the ringwall footing, earthquake"),
        ("BRG-PAD-OPERATING", "Pressure under the tank pad, operating"),
        ("BRG-PAD-HYDROTEST", "Pressure under the tank pad, hydrotest"),
        ("RAFT-BRG", "Pressure under the raft"),
        ("SET-CENTRE", "Settlement at the tank centre"),
        ("SET-EDGE", "Settlement at the tank edge (shell)"),
        ("SET-DIFF", "Differential settlement, centre to edge")]


def measurements(inp: DesignInput, improvement: dict[str, Any], methods: list[dict]) -> dict[str, Any]:
    """Exact numbers: present ground against the requirement and the improved ground, the treated zone, and the
    quantities each method works on. Every number comes from the engine's own checks and geometry."""
    from .geometry import geometry
    from .run import run_checks
    nat = natural(inp, improvement)
    now = {c.check_id: c for c in run_checks(nat)}
    aft = {c.check_id: c for c in run_checks(inp)}
    n = float(improvement.get("settlement_factor") or 1.0)
    sbc_now, sbc_req = improvement.get("sbc_now"), improvement.get("sbc_net")

    compare = []
    if sbc_now is not None and sbc_req is not None:
        gap = float(sbc_req) - float(sbc_now)
        compare.append({"item": "Net safe bearing capacity of the ground", "unit": "kPa", "now": float(sbc_now),
                        "needed": float(sbc_req), "after": float(sbc_req), "ok_now": gap <= 1e-6,
                        "short": max(gap, 0.0), "note": "ground property: the treatment must raise it" if gap > 1e-6
                        else "already enough"})
    for cid, label in ROWS:
        a, b = now.get(cid), aft.get(cid)
        if not a or not b or a.demand is None or a.capacity is None:
            continue
        short = max(a.demand - a.capacity, 0.0)
        compare.append({"item": label, "unit": a.unit, "now": round(a.demand, 1), "limit_now": round(a.capacity, 1),
                        "needed": round(b.capacity, 1), "after": round(b.demand, 1), "ok_now": a.status.value != "FAIL",
                        "short": round(short, 1),
                        "note": (f"over the limit by {short:.1f} {a.unit} ({short / a.capacity * 100:.0f}%)" if short > 0
                                 else f"{a.capacity - a.demand:.1f} {a.unit} to spare") + " on the present ground"})
    soil = []
    rows = nat.soil_layers.rows or []
    imp_rows = inp.soil_layers.rows or []
    for r0, r1 in zip(rows, imp_rows):
        for k, lab, unit in (("Es", "Soil modulus Es", "kPa"), ("Cc", "Compression index Cc", "-"), ("Cr", "Recompression index Cr", "-")):
            v0, v1 = _num(r0.get(k)), _num(r1.get(k))
            if v0 is not None and v1 is not None and n > 1:
                soil.append({"layer": str(r0.get("name") or "layer"), "item": lab, "unit": unit, "now": round(v0, 4),
                             "needed": round(v1, 4), "change": f"{'x' if k == 'Es' else '÷'} {n:g}"})
    es0, es1 = _num(_v(nat, "Es")), _num(_v(inp, "Es"))
    if es0 is not None and es1 is not None and n > 1 and not any(x["item"] == "Soil modulus Es" for x in soil):
        soil.append({"layer": "soil under the tank", "item": "Soil modulus Es", "unit": "kPa", "now": round(es0, 1),
                     "needed": round(es1, 1), "change": f"x {n:g}"})

    g = geometry(inp)
    im = (g.get("ground") or {}).get("improved")
    zone = None
    if im:
        r_ftg = max((x["r_out"] for x in g["rings"]), default=_num(_v(inp, "D")) / 2)
        r_tank = float(_v(inp, "D")) / 2
        h = im["y1"] - im["y0"]
        area = math.pi * im["r"] ** 2
        comp = [l for l in (g["ground"].get("layers") or []) if l.get("compressible")]
        zone = {"diameter": round(2 * im["r"], 2), "radius": round(im["r"], 2), "area": round(area, 1),
                "top_level": round(im["y1"], 3), "bottom_level": round(im["y0"], 3), "thickness": round(h, 2),
                "volume": round(area * h, 0), "tank_diameter": round(2 * r_tank, 2),
                "outer_foundation_diameter": round(2 * r_ftg, 2), "beyond_edge": round(im["r"] - r_ftg, 2),
                "depth_basis": (f"as given: {h:.2f} m below founding level" if _num(_v(inp, "improve_depth"))
                                else "to the bottom of the compressible layer" + ("s" if len(comp) > 1 else "") + " in the soil data"
                                if comp else "a third of the tank diameter below founding level (no layer data: confirm "
                                "the depth of the weak soil by boreholes)"),
                "note": "Minimum zone, as drawn: the contractor's design may extend it."}
        # quantities each method works on, from the zone
        pad = aft.get("BRG-PAD-OPERATING")
        gam = _num(_v(inp, "gamma_soil")) or None
        for m in methods:
            q = []
            nm = m["name"]
            if nm.startswith("Excavate"):
                q = [("Excavation below founding level", f"{h:.2f} m deep over {2 * im['r']:.2f} m diameter"),
                     ("Excavation volume (vertical sides)", f"{area * h:,.0f} m³ plus side slopes and working space"),
                     ("Compacted granular fill", f"{area * h:,.0f} m³ placed and compacted in layers, each layer "
                      "tested for density (IS 2720 Part 28 or 29) against the laboratory maximum (IS 2720 Part 8)"),
                     ("Top of compacted fill", f"{im['y1']:+.3f} m (founding level of the foundation)")]
            elif nm.startswith("Stone columns"):
                q = [("Treated area", f"{area:,.1f} m² ({2 * im['r']:.2f} m diameter)"),
                     ("Column length", f"{h:.2f} m, from {im['y1']:+.3f} m down to {im['y0']:+.3f} m"),
                     ("Performance needed", (f"net SBC {sbc_req:.0f} kPa" if sbc_req else "")
                      + (f", settlement improvement factor {n:g}" if n > 1 else "")),
                     ("Column diameter, spacing and number", "from the contractor's design to IS 15284 (Part 1) for the "
                      "performance above; not calculated here")]
            elif nm.startswith("Preloading"):
                q = [("Area to surcharge", f"{area:,.1f} m² ({2 * im['r']:.2f} m diameter)"),
                     ("Drain length", f"{h:.2f} m, through the compressible soil")]
                if pad and pad.demand:
                    q.append(("Final pressure the surcharge must at least match", f"{pad.demand:.1f} kPa (tank pad "
                              "pressure in operation, from the bearing check)"))
                    if gam:
                        q.append(("Surcharge height for that pressure", f"{pad.demand / gam:.2f} m of fill at "
                                  f"{gam:g} kN/m³ (use the unit weight of the fill actually placed)"))
                q.append(("Drain spacing and waiting time", "from the contractor's consolidation design to IS 15284 "
                          "(Part 2), using the clay's coefficient of consolidation; not calculated here"))
            elif nm.startswith("Vibro"):
                q = [("Treated area", f"{area:,.1f} m²"), ("Treatment depth", f"{h:.2f} m"),
                     ("Probe spacing", "from the contractor's design; prove with SPT / CPT before and after")]
            m["quantities"] = [{"label": a, "value": b} for a, b in q]
    return {"compare": compare, "soil": soil, "zone": zone, "settlement_factor": n}


def guide_for(option: dict) -> Optional[dict]:
    if option.get("status") != "improve" or not option.get("improvement") or not option.get("input"):
        return None
    return guide(DesignInput.model_validate(option["input"]), option["improvement"])
