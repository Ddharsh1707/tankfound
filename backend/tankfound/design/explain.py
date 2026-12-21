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
    "UPL-GLOBAL": ("The weight of the ringwall, footing and soil over it (buoyant below the water table) does not "
                   "give the required factor against the design uplift."),
    "RW-HOOP": ("The fill inside the ring, loaded by the liquid head above it, pushes outward on the ringwall. "
                "The ring resists this in hoop tension T = F D / 2. The hoop bars must carry the factored "
                "tension at 0.87 fy, and the bars provided are not enough."),
    "RW-TENSION": ("Under service hoop tension the concrete itself is in direct tension. IS 3370 limits this stress "
                   "so the ring does not crack. Steel barely helps (it adds (m-1) As to the area); the effective "
                   "fix is a thicker wall."),
    "RW-VERT": "The vertical bars on the two faces are below the minimum wall reinforcement of 0.12%.",
    "WIND-SLIDE": ("With the tank empty, the friction under the bottom (mu x shell, roof and bottom weight, less "
                   "internal pressure uplift) does not give the required factor against the wind shear."),
    "SET": ("Settlement is driven by the tank load over the whole tank area, so changing the ringwall footing "
            "has almost no effect. The soil profile under the pad has to change (improvement, preloading) or "
            "the load has to go down to a stiffer stratum (piles)."),
}


def _cause(c: CheckResult) -> str:
    for prefix in ("BRG-SBC-SUPPORT", "BRG-RW", "BRG-PAD", "FTG-FLEX", "FTG-SHEAR", "ANCH-SEISMIC", "ANCH-WIND",
                   "ANCH-CONC", "ANCH-PULL",
                   "ANCH-J", "SEIS-SLIDE", "WIND-SLIDE", "RW-HOOP", "RW-TENSION", "RW-VERT", "OVT-ANCH",
                   "UPL-GLOBAL", "SET"):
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
    if c.status is Status.REVIEW:
        reasons = [_label(k) for k in c.unverified_inputs]
        if c.clause is not None and not c.clause.verified:
            reasons.append(f"Code clause {c.clause.standard} {c.clause.reference} not yet verified")
        return {"headline": f"Passes numerically{ustr}; engineer review needed. {comp}.",
                "why": "PASS needs every input and code clause verified. Still unverified: " + "; ".join(reasons),
                "inputs": reasons}
    return {"headline": f"PASS{ustr}. {comp}.", "why": ""}
