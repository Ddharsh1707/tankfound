"""Plain-language explanation of each check result.

Explanations are built from the numbers only (no LLM): what was compared,
by how much it failed, why that happens physically, and what can change it.
"""
from __future__ import annotations

from ..core.result import CheckResult, Status
from .schema import FIELD_BY_KEY

CAUSES = {
    "BRG-RW": ("The gross pressure under the ringwall footing (shell and roof load, liquid over the inner "
               "strip, ringwall, footing and soil weights{seis}) is higher than the gross allowable bearing "
               "(net SBC + gamma x Df{inc}). A wider footing spreads the same load over more soil, but only if it widens outward: the inner "
               "projection carries the liquid head through the pad fill, so under a full tank the pressure cannot "
               "fall far below the tank pad pressure."),
    "BRG-PAD": ("The pressure under the tank floor depends only on the tank weight and diameter, so no ringwall "
                "dimension can reduce it. The soil under the tank pad has to carry it: either the ground is "
                "improved, or the load is taken down by piles."),
    "BRG-SBC-SUPPORT": ("The adopted net SBC is higher than IS 6403 gives from the stated soil parameters "
                        "(c, phi, gamma, Df, footing width, FS). Either the soil parameters or the SBC are wrong. "
                        "The geotechnical engineer must agree one basis; the engine never changes soil data."),
    "FTG-FLEX": ("The steel provided (1000/s x bar area) is less than the steel needed for the factored "
                 "cantilever moment p L^2/2, or than the 0.12% minimum."),
    "FTG-SHEAR": ("The nominal shear stress at d from the wall face is higher than the concrete shear strength "
                  "tau_c for the steel ratio provided. A thicker footing raises d and lowers tau_v."),
    "ANCH-SEISMIC": ("The most-loaded anchor carries 4 Mrw/(N d_bc) minus its share of the shell and roof weight. "
                     "This exceeds the allowable tension of one bolt."),
    "ANCH-WIND": ("With the tank empty, the most-loaded anchor carries 4 Mw/(N d_bc) minus its share of the shell "
                  "and roof weight, plus internal pressure uplift. This exceeds the allowable bolt tension."),
    "ANCH-CONC": ("The factored tension on the most-loaded anchor exceeds both the plain-concrete breakout strength "
                  "(small here because the anchor sits close to both faces of a narrow ringwall) and the strength of "
                  "the vertical bars next to the anchor acting as anchor reinforcement."),
    "ANCH-PULL": ("The anchor head bears on too small an area: pull-out (8 Abrg f'c) or side-face blowout of the "
                  "thin wall governs."),
    "ANCH-J": "J above 1.54 means the tank is not stable without mechanical anchorage.",
    "SEIS-SLIDE": ("The seismic base shear exceeds the friction resistance mu x (shell + roof + bottom + product) "
                   "x (1 - 0.4 Av)."),
    "OVT-ANCH": ("The resisting moment 0.5 D (product + bottom + shell/roof + foundation + soil) is less than the "
                 "required ratio times the slab moment Ms."),
    "UPL-GLOBAL": ("The foundation's own weight (ringwall, footing and soil over it, or the raft; buoyant below the "
                   "water table), plus the pile tension capacity where the foundation is piled, does not give the "
                   "required factor against the design uplift."),
    "RW-HOOP": ("The fill inside the ring, loaded by the liquid head above it, pushes outward on the ringwall. "
                "The ring resists this in hoop tension T = F D / 2. The hoop bars must carry the factored "
                "tension at 0.87 fy, and the bars provided are not enough."),
    "RW-TENSION": ("Under service hoop tension the concrete itself is in direct tension. IS 3370 limits this stress "
                   "so the ring does not crack. Steel barely helps (it adds (m-1) As to the area); the effective "
                   "fix is a thicker wall."),
    "RW-RING": ("The loads on the ringwall strip do not act at the centre of the footing (the liquid over the inner "
                "projection pulls the resultant towards the tank). A closed ring cannot tilt like a loose strip: it "
                "takes this twisting couple m = P e by ring bending M = m R around the circumference, which keeps the "
                "soil pressure even but puts hoop tension in the bottom of the footing (inward e) or the top of the "
                "wall (outward e). The circumferential bars there are not enough for the factored ring moment."),
    "RW-VERT": "The vertical bars on the two faces are below the minimum wall reinforcement of 0.12%.",
    "WIND-SLIDE": ("With the tank empty, the friction under the bottom (mu x shell, roof and bottom weight, less "
                   "internal pressure uplift) does not give the required factor against the wind shear."),
    "RAFT-BRG": ("The gross pressure under the raft (tank and raft weight over the raft area, plus Ms/Z in the "
                 "seismic case, or the peak spring pressure under the shell with the Winkler model) is higher than "
                 "the gross allowable bearing. A larger projection spreads the load; otherwise improve the ground or "
                 "use a piled raft."),
    "RAFT-ECC": ("The seismic slab moment divided by the vertical load puts the resultant outside the kern of the "
                 "circular raft (Dr/8), so part of the raft would lift off. A larger raft diameter or more weight "
                 "brings it back inside."),
    "RAFT-FLEX": ("The steel provided in this face is less than the steel needed for the factored plate moment "
                  "(largest of radial and tangential) or the 0.12% minimum. Closer or larger bars fix it; a thicker "
                  "raft raises the lever arm."),
    "RAFT-SHEAR": ("The radial shear at d from the shell line, where the shell load and the liquid meet, exceeds "
                   "the concrete shear strength tau_c. A thicker raft raises d."),
    "RAFT-PUNCH": ("The most-loaded pile pushes up through the raft: the shear stress on the perimeter at d/2 from "
                   "the pile face exceeds ks 0.25 sqrt(fck). Thicken the raft, add pile caps, or spread the load over "
                   "more piles."),
    "RAFT-FLAT": ("Between piles the raft spans like a flat slab. The column-strip moment from M0 = W Ln / 8 needs "
                  "more steel than this face has, or than the minimum."),
    "PILE-COMP": ("The load on the most-loaded pile (its share of the vertical load, plus the overturning share "
                  "M x / sum x^2 in the seismic case) exceeds the safe pile capacity from the geotechnical data. "
                  "More piles, or larger / longer piles with a new capacity from the geotech engineer."),
    "PILE-TENSION": ("Under seismic or wind overturning with little vertical load, the most-loaded pile is pulled "
                     "out of the ground beyond its safe tension capacity."),
    "PILE-LAT": ("The base shear shared equally between the piles exceeds the safe lateral capacity of one pile."),
    "PILE-SET": ("The pile settlement at its safe load (from the load test) is above the project limit."),
    "RB-FLEX": ("The ringwall spans between piles like a continuous beam. Over each pile the top bars, and at "
                "mid-span the bottom bars, are fewer than the factored moment (w L^2/12 and w L^2/24) needs."),
    "RB-SHEAR-MAX": ("The shear stress in the ringwall beam next to the pile exceeds the IS 456 maximum. Stirrups "
                     "cannot fix this: shorten the span (more piles) or enlarge the section."),
    "RB-SHEAR": ("The stirrups provided are less than the shear the concrete cannot carry alone, or than the "
                 "minimum shear reinforcement."),
    "ANCH-SHEAR": ("Friction alone does not hold the tank, so the anchors must take the lateral force. The factored "
                   "shear per anchor (half the anchors effective) exceeds the smallest of the steel, concrete breakout "
                   "toward the nearest face, and pryout strengths. Breakout usually governs in a narrow ringwall."),
    "ANCH-INT": ("The most-loaded anchor carries tension and shear at the same time. Together they use more than "
                 "the ACI 318 interaction allows (1.2 when both ratios exceed 0.2)."),
    "FOUNDATION": "",
    "SET": ("Settlement is driven by the tank load over the whole tank area, so changing the ringwall footing "
            "has almost no effect. The soil profile under the pad has to change (improvement, preloading) or "
            "the load has to go down to a stiffer stratum (piles)."),
}


# The ringwall with footing is checked as the issued calculation CAL-003 does; its checks carry the section number
# in their name, e.g. "(A.5.2)". Their own causes and purposes, by exact check id.
CAL_CAUSES = {
    "BRG-RW-DL": ("The pressure on a 1 m strip of the footing, P/A + M/Z (tank load per metre, ringwall, footing, soil "
                  "over both projections, liquid on the inner half of the wall, and the moment of every load about the "
                  "footing centre), is higher than the net SBC. A wider footing, or one centred under the loads, "
                  "lowers it."),
    "BRG-RW-EL": ("The dead + live pressure plus the seismic part (line load from the overturning moment over b, and "
                  "the base-shear moment 6 Fs (h + D) / b^2) is higher than the net SBC times the seismic increase. A "
                  "wider footing lowers both parts; the increase allowed for seismic comes from the soil report "
                  "(IS 1893 Table 1)."),
    "BRG-RW-WL": ("The dead + live pressure plus the wind part (line load from the wind moment over b, and the "
                  "wind-shear moment) is higher than the net SBC times the wind increase."),
    "BRG-RW-TOTAL": ("The ringwall, footing and soil weight over the footing area plus the full tank load over the "
                     "tank area is higher than the gross capacity (SBC + gamma z) x factor."),
    "BRG-PAD-HYDROTEST": ("The tank load over the tank area plus the pad fill is higher than the gross capacity "
                          "(SBC + gamma z) x factor. No ringwall dimension changes it: the treated ground has to give "
                          "more."),
    "BRG-PAD-OPERATING": ("The tank load over the tank area plus the pad fill is higher than the gross capacity "
                          "(SBC + gamma z) x factor. No ringwall dimension changes it: the treated ground has to give "
                          "more."),
    "SEIS-SLIDE": "Friction mu (Ws + Wr + Wf + Wp)(1 - 0.4 Av) over the base shear V is below the factor of safety.",
    "SEIS-SLIDE-CORR": "Friction over the base shear, with the corroded shell, is below the factor of safety.",
    "SEIS-SLIDE-EMPTY": "Friction mu (Ws + Wr + Wf)(1 - 0.4 Av) over the empty-tank base shear is below the factor of safety.",
    "WIND-OT": "The weight of the empty corroded tank and the foundation x D/2 over the wind moment is below the factor of safety.",
    "WIND-SLIDE": "Friction mu x (empty corroded tank + foundation) over the wind shear is below the factor of safety.",
    "RW-HOOP": "Hoop steel 1.6 T / (0.9 fy) for the service hoop tension T = F D / 2 is more than the bars provided.",
    "RW-HOOP-MIN": "The hoop bars are below 0.0025 x the ringwall cross-section (API 650 B.4.2.3).",
    "RW-HOOP-456": "The factored hoop tension Tu / (0.87 fy) needs more hoop steel than provided.",
    "RW-HORZ": "The hoop bars are below the IS 456 minimum horizontal wall steel.",
    "RW-VERT": "The vertical bars on the two faces are below the IS 456 minimum vertical wall steel.",
    "RW-TENSION": "The factored hoop tension over the wall section, Tu / (t h), is above 0.7 sqrt(fck): a thicker wall lowers it.",
    "FTG-FLEX": "The steel provided (1000/s x bar area) is less than needed for the factored moment q L^2 / 2, or the 0.12% minimum.",
    "FTG-SHEAR": "The shear stress at d from the wall face is above tau_c for the steel provided: a thicker footing lowers it.",
    "UPL-PRESS": "The weight holding the tank and foundation down over the internal-pressure uplift is below the factor of safety.",
    "UPL-CBR": "The foundation weight (buoyant below the water table) plus the liquid over the inside of the wall is less than the design uplift.",
    "UPL-TOTAL": "The total weight with the tank full is less than the design uplift.",
    "UPL-WIND": "The full tank and foundation weight x D/2 over the wind moment is below the factor of safety.",
    "SET-CENTRE": ("Immediate settlement of the footing annulus plus consolidation of the layer under it is more than "
                   "the limit. A stiffer or thicker treated layer, or better soil values from the report, reduce it."),
    "SET-EDGE": ("Immediate settlement of the footing annulus (0.64 of the centre value) plus consolidation under 0.65 "
                 "of the centre stress is more than the limit. A stiffer or thicker treated layer reduces it."),
    "SET-DIFF": "The centre-to-edge difference of the settlement above is more than the limit.",
    "SET-IMM-EDGE": "The Steinbrenner immediate settlement at the tank edge plus under the ringwall is above 300 mm.",
    "SET-IMM-DIFF": "The difference between the tank edge and the ringwall settlement is above pi D / 300.",
    "BRG-SBC-SUPPORT": ("The SBC achieved by the treated layer, q_weak + (q_layer - q_weak) H / Hcr, is less than the "
                        "design SBC: a thicker treated layer or a lower design SBC is needed."),
}
CAL_PURPOSE = {
    "BRG-RW-DL": "Soil pressure under the ringwall footing, dead + live load, must stay within the net SBC (CAL-003 A.5.2.1).",
    "BRG-RW-EL": "Soil pressure under the ringwall footing with the earthquake must stay within the increased SBC (A.5.2.2).",
    "BRG-RW-WL": "Soil pressure under the ringwall footing with wind must stay within the increased SBC (A.5.2.3).",
    "BRG-RW-TOTAL": "Total pressure below the ringwall footing must stay within the gross bearing capacity (A.9.1).",
    "BRG-PAD": "Pressure under the tank at footing level must stay within the gross bearing capacity (A.9.1).",
    "SEIS-SLIDE": "Friction under the tank must resist the earthquake base shear with a factor of safety of 1.5 (A.2).",
    "WIND-OT": "The empty tank and foundation must resist the wind overturning with a factor of safety of 1.5 (A.3.3).",
    "WIND-SLIDE": "The empty tank and foundation must resist wind sliding with a factor of safety of 1.5 (A.3.5).",
    "RW-HOOP": "The hoop bars must carry the ring tension from the liquid, the fill and the base shear (A.6, A.7).",
    "RW-HORZ": "The wall needs the IS 456 minimum horizontal steel (A.7.2).",
    "RW-VERT": "The wall needs the IS 456 minimum vertical steel on both faces (A.7.2).",
    "RW-TENSION": "The ringwall thickness must keep the tensile stress within 0.7 sqrt(fck) (A.7.4).",
    "FTG-FLEX": "The footing bottom bars must carry the cantilever bending from the soil pressure (A.5.3).",
    "FTG-SHEAR": "The footing concrete must resist the one-way shear at d from the wall face (A.5.3.1).",
    "UPL-": "The foundation must hold the tank down against uplift with the required margin (A.8).",
    "SET-IMM": "Immediate settlement by Steinbrenner's method must stay within the limits used in 9.5.",
    "SET-": "Settlement at the centre, at the edge and between them must stay within the tender limits (A.9).",
    "BRG-SBC-SUPPORT": "The treated ground must give at least the SBC used in the design (9.4).",
}


def _is_cal(c: CheckResult) -> bool:
    return any(f"({x}" in c.name for x in ("A.", "9."))


PURPOSE = {
    "BRG-SBC-SUPPORT": "Confirms that the bearing capacity used in the design is backed by soil data (IS 6403) or by plate load tests on improved ground.",
    "BRG-RW": "Pressure under the ringwall footing (tank shell, roof, wall, footing, soil and liquid over the footing) must stay below the safe bearing capacity of the soil.",
    "BRG-PAD": "Pressure under the tank bottom inside the ringwall (liquid head plus pad fill) must stay below the safe bearing capacity of the soil.",
    "FTG-FLEX": "The footing cantilevers out from the wall; its bottom bars must carry the bending from the soil pressure (IS 456).",
    "FTG-SHEAR": "The footing concrete must resist the one-way shear at d from the wall face (IS 456 Table 19).",
    "ANCH-SEISMIC": "During an earthquake the tank tries to rock; the most-loaded anchor bolt must hold the uplift (API 650 Annex E).",
    "ANCH-WIND": "With the tank empty, wind tries to overturn it; the most-loaded anchor must hold the uplift.",
    "ANCH-CONC": "The concrete around each anchor must not break out as a cone when the bolt is pulled (ACI 318 17.6.2), unless anchor reinforcement takes the load.",
    "ANCH-PULL": "The anchor head must not pull through the concrete or blow out the side of the wall (ACI 318 17.6.3, 17.6.4).",
    "ANCH-SHEAR": "When friction cannot stop the tank sliding, the anchors take the lateral force: steel, concrete breakout toward the edge and pryout (ACI 318 17.7).",
    "ANCH-INT": "An anchor with both tension and shear must satisfy the combined check of ACI 318 17.8.",
    "ANCH-J": "For an unanchored tank, the anchorage ratio J shows whether it can resist the earthquake without bolts (API 650 E.6.2.1).",
    "SEIS-SLIDE": "Friction under the tank must resist the earthquake base shear (API 650 E.7.6); otherwise the anchors take it.",
    "WIND-SLIDE": "Friction under the empty tank must resist the wind shear with a factor of safety; otherwise the anchors take it.",
    "RW-HOOP": "The fill and liquid inside push the ringwall outward; hoop bars must carry this ring tension (IS 456).",
    "RW-RING": "The closed ring carries the off-centre load by ring bending; circumferential bars must carry the hoop tension it causes.",
    "RW-TENSION": "The concrete ring must not crack in direct tension under service loads (IS 3370 Table 1).",
    "RW-VERT": "The wall needs at least the minimum vertical steel on both faces (IS 456).",
    "OVT-ANCH": "The foundation with the tank must resist the earthquake overturning moment with the required margin (API 650 E.6.2.3).",
    "UPL-GLOBAL": "The foundation weight must hold down the design uplift (internal pressure / vendor uplift).",
    "SET-CENTRE": "Settlement at the tank centre must stay within the limit (elastic plus consolidation where data exist).",
    "SET-EDGE": "Settlement at the shell must stay within the limit, so nozzles and piping are not overstressed.",
    "SET-DIFF": "The difference between centre and edge settlement must stay within the limit, so the bottom plate is not overstressed.",
    "RAFT-": "The raft must carry the tank in bending, shear and bearing (IS 456, plate on elastic foundation).",
    "PILE-": "Each pile must carry its share in compression, tension and lateral load within its safe capacity.",
    "RB-": "The ringwall spanning between piles must carry the bending and shear as a continuous beam.",
    "SITE-LIQ": "Saturated loose sand can liquefy in an earthquake and lose all bearing (IS 1893 Part 1 Annex F).",
    "SITE-CONSOL": "Clay keeps settling for months or years as water squeezes out; this needs oedometer data to calculate.",
    "FOUNDATION": "This foundation type is not designed by the app.",
}


# Items a complete tank foundation needs that this app does not calculate, and who covers each one.
SCOPE = [
    {"item": "Shell plate thicknesses and shell stability", "ref": "API 650 5.6, E.6.2.2", "by": "Tank vendor",
     "note": "The app uses shell weights only (vendor data, or an API 650 one-foot-method estimate)."},
    {"item": "Bottom and annular plates", "ref": "API 650 5.4, 5.5", "by": "Tank vendor", "note": ""},
    {"item": "Anchor chairs and bolt attachment to the shell", "ref": "API 650 5.12", "by": "Tank vendor",
     "note": "The app checks the anchor bolts and their anchorage into the concrete only."},
    {"item": "Roof plates and roof structure", "ref": "API 650 5.10", "by": "Tank vendor", "note": ""},
    {"item": "Freeboard for the sloshing wave", "ref": "API 650 E.7.2", "by": "Tank vendor", "note": ""},
    {"item": "Nozzle loads and piping flexibility for tank settlement", "ref": "API 650 Annex P", "by": "Piping engineer",
     "note": "Give them the settlements from this design."},
    {"item": "Under-tank leak detection, bitumen-sand layer, drainage", "ref": "API 650 Annex I, Annex B",
     "by": "Foundation designer / client", "note": ""},
    {"item": "Bar detailing: development and lap lengths, bar bending schedule", "ref": "IS 456 26.2, SP 34",
     "by": "Foundation designer", "note": "The app sizes the bars; detailing follows from them."},
    {"item": "Ground improvement design", "ref": "IS 15284 Part 1 / Part 2", "by": "Specialist contractor",
     "note": "To the targets given by the app, proven by load tests."},
    {"item": "Hydrotest procedure and settlement monitoring", "ref": "API 650 7.3.6, API 653 Annex B",
     "by": "Tank contractor", "note": ""},
]


def purpose_of(cid: str, cal: bool = False) -> str:
    if cal:
        for k in sorted(CAL_PURPOSE, key=len, reverse=True):
            if cid.startswith(k):
                return CAL_PURPOSE[k]
    for k in sorted(PURPOSE, key=len, reverse=True):
        if cid.startswith(k):
            return PURPOSE[k]
    return ""


def _cause(c: CheckResult) -> str:
    if _is_cal(c) and c.check_id in CAL_CAUSES:
        return CAL_CAUSES[c.check_id]
    for prefix in ("BRG-SBC-SUPPORT", "BRG-RW", "BRG-PAD", "FTG-FLEX", "FTG-SHEAR", "ANCH-SEISMIC", "ANCH-WIND",
                   "ANCH-CONC", "ANCH-PULL", "ANCH-SHEAR", "ANCH-INT",
                   "ANCH-J", "SEIS-SLIDE", "WIND-SLIDE", "RW-HOOP", "RW-RING", "RW-TENSION", "RW-VERT", "OVT-ANCH",
                   "UPL-GLOBAL", "RAFT-BRG", "RAFT-ECC", "RAFT-FLEX", "RAFT-SHEAR", "RAFT-PUNCH", "RAFT-FLAT",
                   "PILE-COMP", "PILE-TENSION", "PILE-LAT", "PILE-SET", "RB-SHEAR-MAX", "RB-SHEAR", "RB-FLEX",
                   "SET"):
        if c.check_id.startswith(prefix):
            t = CAUSES[prefix]
            if prefix == "BRG-RW":
                t = t.format(seis=", plus the seismic overturning line load 1.273 Mrw/D^2"
                             if "SEISMIC" in c.check_id else "",
                             inc=", with the stated increase factor" if c.check_id != "BRG-RW-OPERATING" else "")
            return t
    return ""


def _label(key: str) -> str:
    base = key.split(" (")[0]
    f = FIELD_BY_KEY.get(base)
    if f:
        return f"{f.label} [{f.unit}]" + key[len(base):]
    return {"shell_courses": "Shell course table", "soil_layers": "Soil layer table"}.get(base, key)


def _fmt(x: float) -> str:
    return f"{x:,.3g}" if abs(x) < 10 else f"{x:,.1f}"


def explain_check(c: CheckResult) -> dict:
    out = _explain(c)
    out["purpose"] = purpose_of(c.check_id, _is_cal(c))
    if c.status is Status.PASS and c.utilisation is not None and c.utilisation > 0.95:
        out["near_limit"] = True
    return out


def _explain(c: CheckResult) -> dict:
    if c.status is Status.NOT_CHECKED:
        items = [_label(m) for m in c.missing_inputs]
        return {"headline": "Not checked: " + "; ".join(items),
                "why": "A required input is missing, invalid, or the module is not built yet. "
                       "Nothing is assumed in its place.", "inputs": items}
    word = {"<=": "at most", "<": "below", ">=": "at least", ">": "above"}[c.comparator]
    comp = f"{c.name}: {_fmt(c.demand)} {c.unit} against a limit of {word} {_fmt(c.capacity)} {c.unit}"
    util = c.utilisation
    if c.status is Status.FAIL:
        short = abs(c.difference or 0.0)
        head = f"FAIL. {comp}. It is short by {_fmt(short)} {c.unit} (utilisation {util:.0%})."
        return {"headline": head, "why": _cause(c), "actions": c.corrective_actions,
                "load_case": c.load_case}
    ustr = f" (utilisation {util:.0%})" if util is not None else ""
    return {"headline": f"PASS{ustr}. {comp}.", "why": ""}
