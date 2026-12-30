"""Which standard each design value comes from, and the Indian-standard choices the user can pick from.

Every grade and value listed here is the value tabulated in the standard named next to it; nothing is derived.
"""
from __future__ import annotations

import re
from typing import Optional

# ---------------------------------------------------------------- choices the user can pick (value sets)

CHOICES: dict[str, list[dict]] = {
    # IS 456:2000 Table 2 (grades of concrete); fck in N/mm2 = MPa
    "fck": [{"label": f"M{g} (IS 456 Table 2)", "values": {"fck": float(g)}} for g in (20, 25, 30, 35, 40, 45, 50)],
    # IS 1786:2008 high-strength deformed bars: grade = characteristic 0.2% proof stress
    "fy": [{"label": f"Fe {g} (IS 1786)", "values": {"fy": float(g)}} for g in (415, 500, 550, 600)],
    # IS 2062:2011 Table 2: yield stress for thickness < 20 mm
    "annular_Fy": [{"label": f"IS 2062 {n} (fy {v} MPa, t < 20 mm)", "values": {"annular_Fy": float(v)}}
                   for n, v in (("E250", 250), ("E350", 350), ("E410", 410))],
    # anchor bolts: IS 2062 round bar grades (yield / ultimate, t < 20 mm) or IS 1367 (Part 3) property classes
    # (nominal yield / tensile strength)
    "anchor": [
        {"label": "IS 2062 E250 rod (fy 250, fu 410)", "values": {"anchor_fy": 250.0, "anchor_fu": 410.0}},
        {"label": "IS 2062 E350 rod (fy 350, fu 490)", "values": {"anchor_fy": 350.0, "anchor_fu": 490.0}},
        {"label": "IS 1367 (Part 3) class 4.6 (fy 240, fu 400)", "values": {"anchor_fy": 240.0, "anchor_fu": 400.0}},
        {"label": "IS 1367 (Part 3) class 5.6 (fy 300, fu 500)", "values": {"anchor_fy": 300.0, "anchor_fu": 500.0}},
        {"label": "IS 1367 (Part 3) class 8.8 (fy 640, fu 800)", "values": {"anchor_fy": 640.0, "anchor_fu": 800.0}},
    ],
}
CHOICE_OF = {"fck": "fck", "fy": "fy", "annular_Fy": "annular_Fy", "anchor_fy": "anchor", "anchor_fu": "anchor"}

# IS 3370 (Part 2):2009 Table 1: permissible direct tension in concrete (N/mm2) by grade
SIGMA_CT = {20.0: 1.2, 25.0: 1.3, 30.0: 1.5, 35.0: 1.6, 40.0: 1.7}

# ISO 261 coarse thread pitches (mm) for anchor bolt sizes, used for the tensile stress area
PITCH = {20: 2.5, 22: 2.5, 24: 3.0, 27: 3.0, 30: 3.5, 33: 3.5, 36: 4.0, 39: 4.0, 42: 4.5, 45: 4.5, 48: 5.0,
         52: 5.0, 56: 5.5, 60: 5.5, 64: 6.0}


# ---------------------------------------------------------------- what standard a value comes from

INTL_NOTES = {
    "API 650": "API 650 is the tank code named in this project's code list, so it is kept for tank loads, plates and "
               "anchorage.",
    "API 650 seismic": "Tank seismic forces by API 650 Annex E, using the IS 1893 (Part 1) zone factor. The Indian "
                       "alternative is IS 1893 (Part 2):2014 for liquid storage tanks; it is not built into this app.",
    "ACI 318": "Anchor capacity in concrete (breakout, pryout) by ACI 318 Chapter 17: IS 456 does not give these "
               "checks.",
    "USACE": "Typical-value table for soil modulus; replace with the value from the soil report (IS 1892 "
             "investigation).",
}


def classify(key: str, basis: str) -> dict:
    """{kind, code, note}: kind is user / indian / international / project / assumption."""
    b = basis or ""
    low = b.lower()
    if low.startswith(("your answer", "your rate", "changed by you", "soil report (your answer)", "vendor (your answer)",
                       "tender / vendor (your answer)", "your answer (")):
        return {"kind": "user", "code": "Your value", "note": ""}
    if "project tender" in low or "project workbook" in low:
        return {"kind": "project", "code": "Project", "note": "From the project tender / workbook for this tank."}
    if re.search(r"\bAPI 650\b", b):
        sub = "API 650 seismic" if key in ("Ai", "Ac", "Av") else "API 650"
        return {"kind": "international", "code": "API 650", "note": INTL_NOTES[sub]}
    if "ACI 318" in b:
        return {"kind": "international", "code": "ACI 318", "note": INTL_NOTES["ACI 318"]}
    if "USACE" in b:
        return {"kind": "international", "code": "USACE", "note": INTL_NOTES["USACE"]}
    m = re.search(r"\bIS \d+(?:-\d+)?(?:\s*\(Part \d+\))?(?::\d{4})?", b)
    if m or "CPWD" in b:
        return {"kind": "indian", "code": m.group(0).strip() if m else "CPWD DSR", "note": ""}
    return {"kind": "assumption", "code": "Assumed", "note": "Engineering assumption, not a code value: confirm or "
                                                             "change it."}


# Company standard: number of anchor bolts per tank. The app never changes it on its own; the engineer can lock or
# unlock it in the search limits (meta.limits["n_anchors"]).
STANDARD_ANCHORS = 32
# Standard metric anchor bolt sizes the app may offer when the count is fixed (bolt size to be confirmed with the
# tank vendor)
BOLT_SIZES = (24.0, 30.0, 36.0, 42.0, 48.0, 56.0, 64.0)


def root_area(d_mm: float) -> Optional[float]:
    """Net (root) area of a metric coarse bolt, mm2: minor diameter d3 = d - 1.22687 p (ISO 724). API 650 5.12.2
    applies the allowable anchor stress to this area."""
    p = PITCH.get(int(round(d_mm)))
    if p is None or abs(d_mm - round(d_mm)) > 1e-6:
        return None
    import math
    return math.pi / 4 * (d_mm - 1.22687 * p) ** 2


def anchor_allow_api(d_mm: float, fy: float) -> Optional[float]:
    """API 650 Table 5.21 allowable tension per anchor for wind and seismic: 0.8 Fy on the root area, Fy <= 380 MPa."""
    Ar = root_area(d_mm)
    return None if Ar is None else 0.8 * min(fy, 380.0) * Ar / 1000.0


# IS 456 Table 21 permissible bending compression (MPa), for the modular ratio m = 280 / (3 sigma_cbc), B-1.3(d)
SIGMA_CBC = {15.0: 5.0, 20.0: 7.0, 25.0: 8.5, 30.0: 10.0, 35.0: 11.5, 40.0: 13.0, 45.0: 14.5, 50.0: 16.0}


def tensile_area(d_mm: float) -> Optional[float]:
    """Tensile stress area of a metric coarse bolt (mm2), or None for a size without a standard coarse pitch."""
    p = PITCH.get(int(round(d_mm)))
    if p is None or abs(d_mm - round(d_mm)) > 1e-6:
        return None
    import math
    return math.pi / 4 * (d_mm - 0.9382 * p) ** 2
