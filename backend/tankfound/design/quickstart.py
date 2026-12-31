"""Quick start: a few questions -> a complete input with every default sourced, then the safe option.

Every value this module fills in carries its basis:
  * city -> seismic zone (IS 1893 (Part 1):2016 list of towns; the 2025 revision was withdrawn in March 2026)
            and basic wind speed (IS 875 (Part 3):2015, Annex A as substituted by Amendment 2, June 2020);
  * seismic coefficients Ai, Ac by API 650 Annex E for sites outside the USA (E.4.3: Ss = 2.5 Sp, S1 = 1.25 Sp;
    Q = 1, K = 1.5, TL = 4 s; Fa, Fv from Tables E-1, E-2; Rwi, Rwc from Table E-4);
  * wind factors k1, k2 from IS 875-3 Tables 1 and 2; Kd = Ka = Kc = 1.0 (no reduction, conservative);
  * tank shell by the API 650 one-foot method (5.6.3.2) with the material's allowable stresses (5.6.2.1:
    Sd = min(2/3 Fy, 2/5 Fu), St = min(3/4 Fy, 3/7 Fu)) and the minimum thicknesses of 5.6.1.1; bottom 6 mm
    (5.4.1); roof plates 5 mm (5.10.2.2) - only when the vendor weights are not given;
  * soil without a report: presumptive safe bearing capacity of IS 1904:1986 Table 1 and the lower bound of the
    typical elastic modulus range of USACE EM 1110-1-1904 Table D-3 - flagged as presumptive;
  * concrete, steel, load factors and criteria from IS 456, IS 3370, API 650 and the project tender values.
Values entered by the user always win over these defaults.
"""
from __future__ import annotations

import json

import bisect
import math
from typing import Any, Optional

from .costing import OBJECTIVES, suggested
from .standards import CHOICE_OF, CHOICES, SIGMA_CT, STANDARD_ANCHORS, anchor_allow_api, classify, root_area, tensile_area
from .advisor import advise
from .run import DesignInput

G_ACC = 9.80665

# ------------------------------------------------------------------ cities
# Zone: IS 1893 (Part 1):2016 list of important towns (as published by BIS / MoES).
# Vb: IS 875 (Part 3):2015 Annex A, substituted by Amendment No. 2 (June 2020).
CITIES: dict[str, dict[str, Any]] = {
    'Agra': {'state': 'Uttar Pradesh', 'zone': 'III', 'vb': 47},
    'Ahmedabad': {'state': 'Gujarat', 'zone': 'III', 'vb': 39},
    'Ajmer': {'state': 'Rajasthan', 'zone': 'II', 'vb': 47},
    'Allahabad (Prayagraj)': {'state': 'Uttar Pradesh', 'zone': 'II', 'aliases': ['Prayagraj', 'Allahabad']},
    'Almora': {'state': 'Uttarakhand', 'zone': 'IV', 'vb': 39},
    'Ambala': {'state': 'Haryana', 'zone': 'IV'},
    'Amritsar': {'state': 'Punjab', 'zone': 'IV', 'vb': 50},
    'Asansol': {'state': 'West Bengal', 'zone': 'III', 'vb': 47},
    'Aurangabad': {'state': 'Maharashtra', 'zone': 'II', 'vb': 39, 'aliases': ['Chhatrapati Sambhajinagar']},
    'Bahraich': {'state': 'Uttar Pradesh', 'zone': 'IV', 'vb': 50, 'aliases': ['Baharich']},
    'Barauni': {'state': 'Bihar', 'zone': 'IV', 'vb': 47},
    'Bareilly': {'state': 'Uttar Pradesh', 'zone': 'III', 'vb': 50},
    'Belagavi': {'state': 'Karnataka', 'zone': 'III', 'aliases': ['Belgaum']},
    'Bengaluru': {'state': 'Karnataka', 'zone': 'II', 'vb': 33, 'aliases': ['Bangalore']},
    'Bhatinda': {'state': 'Punjab', 'zone': 'III', 'vb': 47, 'aliases': ['Bathinda']},
    'Bhilai': {'state': 'Chhattisgarh', 'zone': 'II', 'vb': 44},
    'Bhopal': {'state': 'Madhya Pradesh', 'zone': 'II', 'vb': 47},
    'Bhubaneswar': {'state': 'Odisha', 'zone': 'III', 'vb': 50, 'aliases': ['Bhubaneshwar']},
    'Bhuj': {'state': 'Gujarat', 'zone': 'V', 'vb': 50},
    'Bijapur': {'state': 'Karnataka', 'zone': 'III', 'aliases': ['Vijayapura']},
    'Bikaner': {'state': 'Rajasthan', 'zone': 'III', 'vb': 47},
    'Bokaro': {'state': 'Jharkhand', 'zone': 'III', 'vb': 39},
    'Bulandshahr': {'state': 'Uttar Pradesh', 'zone': 'IV'},
    'Burdwan': {'state': 'West Bengal', 'zone': 'III', 'aliases': ['Bardhaman']},
    'Chandigarh': {'state': 'Chandigarh', 'zone': 'IV', 'vb': 50},
    'Chennai': {'state': 'Tamil Nadu', 'zone': 'III', 'vb': 50},
    'Chitradurga': {'state': 'Karnataka', 'zone': 'II'},
    'Coimbatore': {'state': 'Tamil Nadu', 'zone': 'III', 'vb': 39},
    'Cuddalore': {'state': 'Tamil Nadu', 'zone': 'III'},
    'Cuttack': {'state': 'Odisha', 'zone': 'III', 'vb': 50},
    'Darbhanga': {'state': 'Bihar', 'zone': 'V', 'vb': 47},
    'Darjeeling': {'state': 'West Bengal', 'zone': 'IV', 'vb': 47},
    'Dehradun': {'state': 'Uttarakhand', 'zone': 'IV', 'vb': 39, 'aliases': ['Dehra Dun']},
    'Delhi': {'state': 'Delhi', 'zone': 'IV', 'vb': 50, 'aliases': ['New Delhi']},
    'Dharmapuri': {'state': 'Tamil Nadu', 'zone': 'III'},
    'Dharwad': {'state': 'Karnataka', 'zone': 'III'},
    'Durgapur': {'state': 'West Bengal', 'zone': 'III', 'vb': 47},
    'Gangtok': {'state': 'Sikkim', 'zone': 'IV', 'vb': 47},
    'Gaya': {'state': 'Bihar', 'zone': 'III', 'vb': 39},
    'Goa (Panaji)': {'state': 'Goa', 'zone': 'III', 'vb': 39, 'aliases': ['Panjim', 'Panaji', 'Goa']},
    'Gorakhpur': {'state': 'Uttar Pradesh', 'zone': 'IV', 'vb': 47},
    'Gulbarga': {'state': 'Karnataka', 'zone': 'II', 'aliases': ['Kalaburagi']},
    'Guwahati': {'state': 'Assam', 'zone': 'V', 'vb': 50},
    'Hyderabad': {'state': 'Telangana', 'zone': 'II', 'vb': 44},
    'Imphal': {'state': 'Manipur', 'zone': 'V', 'vb': 44},
    'Jabalpur': {'state': 'Madhya Pradesh', 'zone': 'III', 'vb': 39},
    'Jaipur': {'state': 'Rajasthan', 'zone': 'II', 'vb': 47},
    'Jamshedpur': {'state': 'Jharkhand', 'zone': 'II', 'vb': 47},
    'Jhansi': {'state': 'Uttar Pradesh', 'zone': 'II', 'vb': 47},
    'Jodhpur': {'state': 'Rajasthan', 'zone': 'II', 'vb': 47},
    'Jorhat': {'state': 'Assam', 'zone': 'V'},
    'Kakrapar': {'state': 'Gujarat', 'zone': 'III', 'aliases': ['Kakrapara']},
    'Kalpakkam': {'state': 'Tamil Nadu', 'zone': 'III', 'aliases': ['Kalapakkam']},
    'Kanchipuram': {'state': 'Tamil Nadu', 'zone': 'III'},
    'Kanpur': {'state': 'Uttar Pradesh', 'zone': 'III', 'vb': 47},
    'Karwar': {'state': 'Karnataka', 'zone': 'III'},
    'Kohima': {'state': 'Nagaland', 'zone': 'V', 'vb': 44},
    'Kolkata': {'state': 'West Bengal', 'zone': 'III', 'vb': 50},
    'Kota': {'state': 'Rajasthan', 'zone': 'II'},
    'Kozhikode (Calicut)': {'state': 'Kerala', 'zone': 'III', 'vb': 39, 'aliases': ['Calicut', 'Kozhikode']},
    'Kurnool': {'state': 'Andhra Pradesh', 'zone': 'II', 'vb': 39},
    'Lakshadweep (Kavaratti)': {'state': 'Lakshadweep', 'vb': 39},
    'Lucknow': {'state': 'Uttar Pradesh', 'zone': 'III', 'vb': 50},
    'Ludhiana': {'state': 'Punjab', 'zone': 'IV', 'vb': 50, 'aliases': ['Ludhiyana']},
    'Madurai': {'state': 'Tamil Nadu', 'zone': 'II', 'vb': 39},
    'Mandi': {'state': 'Himachal Pradesh', 'zone': 'V', 'vb': 39},
    'Mangaluru': {'state': 'Karnataka', 'zone': 'III', 'vb': 39, 'aliases': ['Mangalore']},
    'Monghyr': {'state': 'Bihar', 'zone': 'IV', 'aliases': ['Munger']},
    'Moradabad': {'state': 'Uttar Pradesh', 'zone': 'IV', 'vb': 50},
    'Mumbai': {'state': 'Maharashtra', 'zone': 'III', 'vb': 44},
    'Mysuru': {'state': 'Karnataka', 'zone': 'II', 'vb': 33, 'aliases': ['Mysore']},
    'Nagarjunasagar': {'state': 'Telangana', 'zone': 'II'},
    'Nagpur': {'state': 'Maharashtra', 'zone': 'II', 'vb': 44},
    'Nainital': {'state': 'Uttarakhand', 'zone': 'IV', 'vb': 47},
    'Nashik': {'state': 'Maharashtra', 'zone': 'III', 'vb': 39, 'aliases': ['Nasik']},
    'Nellore': {'state': 'Andhra Pradesh', 'zone': 'III', 'vb': 50},
    'Osmanabad': {'state': 'Maharashtra', 'zone': 'III', 'aliases': ['Dharashiv']},
    'Patiala': {'state': 'Punjab', 'zone': 'III', 'vb': 50},
    'Patna': {'state': 'Bihar', 'zone': 'IV', 'vb': 47},
    'Pilibhit': {'state': 'Uttar Pradesh', 'zone': 'IV'},
    'Port Blair': {'state': 'Andaman and Nicobar Islands', 'zone': 'V', 'vb': 44, 'zone_basis': 'IS 1893 Fig. 1 map: all of Andaman and Nicobar Islands is zone V'},
    'Puducherry': {'state': 'Puducherry', 'zone': 'II', 'vb': 50, 'aliases': ['Pondicherry']},
    'Pune': {'state': 'Maharashtra', 'zone': 'III', 'vb': 39},
    'Raipur': {'state': 'Chhattisgarh', 'zone': 'II', 'vb': 44},
    'Rajkot': {'state': 'Gujarat', 'zone': 'III', 'vb': 39},
    'Ranchi': {'state': 'Jharkhand', 'zone': 'II', 'vb': 39},
    'Roorkee': {'state': 'Uttarakhand', 'zone': 'IV', 'vb': 50},
    'Rourkela': {'state': 'Odisha', 'zone': 'II', 'vb': 39},
    'Sadiya': {'state': 'Assam', 'zone': 'V'},
    'Salem': {'state': 'Tamil Nadu', 'zone': 'III'},
    'Shimla': {'state': 'Himachal Pradesh', 'zone': 'IV', 'vb': 39, 'aliases': ['Simla']},
    'Sironj': {'state': 'Madhya Pradesh', 'zone': 'II'},
    'Solapur': {'state': 'Maharashtra', 'zone': 'III'},
    'Srinagar': {'state': 'Jammu and Kashmir', 'zone': 'V', 'vb': 39},
    'Surat': {'state': 'Gujarat', 'zone': 'III', 'vb': 44},
    'Tarapur': {'state': 'Maharashtra', 'zone': 'III'},
    'Tezpur': {'state': 'Assam', 'zone': 'V'},
    'Thane': {'state': 'Maharashtra', 'zone': 'III'},
    'Thanjavur': {'state': 'Tamil Nadu', 'zone': 'II'},
    'Thiruvananthapuram': {'state': 'Kerala', 'zone': 'III', 'vb': 39, 'aliases': ['Trivandrum']},
    'Tiruchirappalli': {'state': 'Tamil Nadu', 'zone': 'II', 'vb': 47, 'aliases': ['Trichy', 'Tiruchirapalli']},
    'Tiruvannamalai': {'state': 'Tamil Nadu', 'zone': 'III', 'aliases': ['Tiruvennamalai']},
    'Udaipur': {'state': 'Rajasthan', 'zone': 'II', 'vb': 47},
    'Vadodara': {'state': 'Gujarat', 'zone': 'III', 'vb': 39},
    'Varanasi': {'state': 'Uttar Pradesh', 'zone': 'III', 'vb': 47},
    'Vellore': {'state': 'Tamil Nadu', 'zone': 'III'},
    'Vijayawada': {'state': 'Andhra Pradesh', 'zone': 'III', 'vb': 50, 'aliases': ['Vijaywada', 'Bezawada']},
    'Visakhapatnam': {'state': 'Andhra Pradesh', 'zone': 'II', 'vb': 50, 'aliases': ['Vizag', 'Vishakhapatnam']},
}
_TOWNS: Optional[list] = None


def towns() -> list[dict]:
    """Every Indian town in GeoNames (population 500 and over), built by scripts/build_towns.py: state, coordinates,
    seismic zone (code list, else the digitised IS 1893 zone map, conservative near boundaries) and basic wind speed
    (code list, else an estimate from listed towns within 300 km that must be confirmed on IS 875 Fig. 1)."""
    global _TOWNS
    if _TOWNS is None:
        import json
        from pathlib import Path
        _TOWNS = json.loads((Path(__file__).parent / "data" / "towns.json").read_text(encoding="utf-8"))
    return _TOWNS


def _norm(x: str) -> str:
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower() if ch.isalpha())


def find_town(name: str) -> Optional[dict]:
    """'Bharuch' or 'Bharuch, Gujarat'. Largest town of that name wins when no state is given."""
    if not name:
        return None
    nm, _, st = name.partition(",")
    k, st = _norm(nm), st.strip().lower()
    hits = [t for t in towns() if (_norm(t["a"]) == k or _norm(t["n"]) == k) and (not st or t["s"].lower() == st)]
    return max(hits, key=lambda t: t.get("p", 0)) if hits else None


ZONE_Z = {"II": 0.10, "III": 0.16, "IV": 0.24, "V": 0.36}         # IS 1893 (Part 1):2016 Table 3
WIND_SPEEDS = [33, 39, 44, 47, 50, 55]                            # IS 875-3 Fig. 1 zones

# ------------------------------------------------------------------ tables
_SS = [0.25, 0.5, 0.75, 1.0, 1.25]
_S1 = [0.1, 0.2, 0.3, 0.4, 0.5]
FA = {"A": [0.8] * 5, "B": [1.0] * 5, "C": [1.2, 1.2, 1.1, 1.0, 1.0], "D": [1.6, 1.4, 1.2, 1.1, 1.0],
      "E": [2.5, 1.7, 1.2, 0.9, 0.9]}                              # API 650 Table E-1
FV = {"A": [0.8] * 5, "B": [1.0] * 5, "C": [1.7, 1.6, 1.5, 1.4, 1.3], "D": [2.4, 2.0, 1.8, 1.6, 1.5],
      "E": [3.5, 3.2, 2.8, 2.4, 2.4]}                              # API 650 Table E-2
K1_100 = {33: 1.05, 39: 1.06, 44: 1.07, 47: 1.07, 50: 1.08, 55: 1.08}   # IS 875-3 Table 1, 100-year life
K2 = {1: [(10, 1.05), (15, 1.09), (20, 1.12), (30, 1.15), (50, 1.20)],  # IS 875-3 Table 2
      2: [(10, 1.00), (15, 1.05), (20, 1.07), (30, 1.12), (50, 1.17)],
      3: [(10, 0.91), (15, 0.97), (20, 1.01), (30, 1.06), (50, 1.12)],
      4: [(10, 0.80), (15, 0.80), (20, 0.80), (30, 0.97), (50, 1.10)]}
IMPORTANCE = {"I": 1.0, "II": 1.25, "III": 1.5}                    # API 650 E.5.1.2 (Seismic Use Group)
MATERIALS = {"IS 2062 E250": (250.0, 410.0), "ASTM A36": (250.0, 400.0), "ASTM A516 Gr 70": (260.0, 485.0)}
PRODUCTS = {"Water": 1000.0, "Acetic acid (glacial)": 1049.0, "Diesel / HSD": 850.0, "Petrol / gasoline": 740.0,
            "Crude oil": 870.0, "Other (enter density)": None}
# IS 1904:1986 Table 1 presumptive SBC (kPa); Es = lower bound of USACE EM 1110-1-1904 Table D-3 (tsf x 95.76)
SOILS = {
    "Hard / stiff clay (dry, in deep bed)": dict(kind="clay", sbc=440, es=500 * 95.76, nu=0.4, g=19, site="D", cohesive=True, eq="B"),
    "Medium clay (indented by thumbnail)": dict(kind="clay", sbc=245, es=200 * 95.76, nu=0.4, g=18, site="D", cohesive=True, eq="B"),
    "Moist clay / sand-clay mix (thumb pressure)": dict(kind="clay", sbc=150, es=200 * 95.76, nu=0.4, g=18, site="D", cohesive=True, eq="C"),
    "Soft clay (moderate thumb pressure)": dict(kind="soft clay", sbc=100, es=50 * 95.76, nu=0.4, g=17, site="E", cohesive=True, eq="C"),
    "Very soft clay (thumb penetrates)": dict(kind="soft clay", sbc=50, es=5 * 95.76, nu=0.45, g=16, site="E", cohesive=True, eq="C"),
    "Compact gravel / sand and gravel": dict(kind="gravel", sbc=440, es=1000 * 95.76, nu=0.3, g=20, site="D", cohesive=False, eq="B"),
    "Dense coarse sand (compact, dry)": dict(kind="sand", sbc=440, es=250 * 95.76, nu=0.3, g=19, site="D", cohesive=False, eq="B"),
    "Medium sand": dict(kind="sand", sbc=245, es=250 * 95.76, nu=0.3, g=18, site="D", cohesive=False, eq="B"),
    "Fine / silty or loose sand": dict(kind="sand", sbc=150, es=100 * 95.76, nu=0.3, g=17, site="E", cohesive=False, eq="C"),
}
EQ_INCREASE = {"A": 1.5, "B": 1.25, "C": 1.0}                    # IS 1893 (Part 1):2016 6.3.5.2, Table 1
EQ_FOR_REPORT = {"Rock / very dense soil (N > 50)": "A", "Stiff soil (N 15-50)": "B", "Soft soil (N < 15)": "C"}
SITE_FOR_REPORT = {"Rock / very dense soil (N > 50)": "C", "Stiff soil (N 15-50)": "D", "Soft soil (N < 15)": "E"}


def _interp(xs: list[float], ys: list[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect.bisect_right(xs, x) - 1
    return ys[i] + (ys[i + 1] - ys[i]) * (x - xs[i]) / (xs[i + 1] - xs[i])


def seismic(Z: float, site: str, I: float, D: float, HL: float, anchored: bool = True, p: Optional[dict] = None) -> dict:
    """API 650 Annex E coefficients for a site defined by a design-level peak ground acceleration Sp (E.4.3).
    IS 1893-1:2016 Z is the MCE zone factor; the design basis earthquake is Z/2 (6.4.2), so Sp = Z/2.
    p: parameters the user set (Q, K, TL, Rwi, Rwc, Fa, Fv, and the Sa/g factors of So, Ss, S1)."""
    p = p or {}
    Sp = Z / 2.0
    Ss, S1 = p.get("Ss_f", 2.5) * Sp, p.get("S1_f", 1.25) * Sp
    Fa = p["Fa"] if p.get("Fa") else _interp(_SS, FA[site], Ss)
    Fv = p["Fv"] if p.get("Fv") else _interp(_S1, FV[site], S1)
    So = p.get("So_f", 1.0) * Sp
    Q, K, TL = p.get("Q", 1.0), p.get("K", 1.5), p.get("TL", 4.0)
    Rwi, Rwc = (4.0, 2.0) if anchored else (3.5, 2.0)
    Rwi, Rwc = p.get("Rwi", Rwi), p.get("Rwc", Rwc)
    Ai = max(2.5 * Q * Fa * So * I / Rwi, 0.007)
    Ts = Fv * S1 / (Fa * Ss)
    Ks = 0.578 / math.sqrt(math.tanh(3.68 * HL / D))
    Tc = 1.8 * Ks * math.sqrt(D)
    if Tc <= TL:
        Ac = 2.5 * K * Q * Fa * So * (Ts / Tc) * I / Rwc
    else:
        Ac = 2.5 * K * Q * Fa * So * (Ts * TL / Tc ** 2) * I / Rwc
    Ac = min(Ac, Ai)
    return {"Sp": Sp, "Ss": Ss, "S1": S1, "Fa": Fa, "Fv": Fv, "So": So, "Rwi": Rwi, "Rwc": Rwc, "Ai": Ai, "Ac": Ac,
            "Ts": Ts, "Tc": Tc}


def k2_at(category: int, h: float) -> float:
    pts = K2[category]
    return _interp([p[0] for p in pts], [p[1] for p in pts], h)


def shell_courses(D: float, H: float, HL: float, G: float, material: str, course_h: float = 2.5) -> list[dict]:
    """API 650 one-foot method, CA 0, rounded up to whole mm."""
    Fy, Fu = MATERIALS[material]
    Sd, St = min(2 / 3 * Fy, 2 / 5 * Fu), min(3 / 4 * Fy, 3 / 7 * Fu)
    tmin = 5.0 if D < 15 else 6.0 if D < 36 else 8.0 if D <= 60 else 10.0
    rows, z = [], 0.0
    n = math.ceil(H / course_h - 1e-9)
    for i in range(n):
        h = min(course_h, H - z)
        Hc = HL - z
        td = 4.9 * D * (Hc - 0.3) * G / Sd if Hc > 0.3 else 0.0
        tt = 4.9 * D * (Hc - 0.3) / St if Hc > 0.3 else 0.0
        t = math.ceil(max(td, tt, tmin) - 1e-9)
        rows.append({"height_m": round(h, 3), "thickness_mm": float(t), "ca_mm": 0})
        z += h
    return rows


def anchor_tensile_area(d_mm: float) -> float:
    pitch = {24: 3.0, 30: 3.5, 36: 4.0, 42: 4.5, 48: 5.0, 56: 5.5, 64: 6.0}[int(d_mm)]
    return math.pi / 4 * (d_mm - 0.9382 * pitch) ** 2


# Answers read from workbook MISPL-9003-C215-112-STR-CAL-003 rev 00 (18-12-2026), tank 112-TT-CR-019C&D at Dahej.
EXAMPLES = {"112-TT-CR-019C&D (workbook CAL-003 rev 00)": {"city": "Dahej (Bharuch)", "zone": "III", "vb": "44", "coast": "No", "terrain": "Sea coast / flat open land (category 1)", "D": "27", "H": "20", "HL": "18", "product": "Other (enter density)", "rho": "1020", "roof": "cone", "pressure": "1.0", "uplift": "6747", "uplift_vendor": "6747", "hazard": "Essential / toxic (SUG III)", "life": "100 years", "report": "Yes", "sbc": "150", "es": "20000", "site": "Stiff soil (N 15-50)", "gwt": "Shallow (at ground level)", "pad": "1.7", "Df": "1.0", "material": "IS 2062 E250", "empty_t": "262", "operating_t": "11974", "hydrotest_t": "11713.1", "piles": "No"},
            "112-TT-CR-019C&D (calculation and drawing rev 00, 21-12-2026)": {"city": "Dahej (Bharuch)", "zone": "III", "vb": "44", "coast": "No", "terrain": "Sea coast / flat open land (category 1)", "D": "27", "H": "20", "HL": "18", "product": "Other (enter density)", "rho": "1020", "roof": "cone", "pressure": "1.0", "uplift": "6747", "uplift_vendor": "6747", "hazard": "Essential / toxic (SUG III)", "life": "100 years", "report": "Yes", "sbc": "150", "es": "20000", "site": "Stiff soil (N 15-50)", "gwt": "Shallow (at ground level)", "pad": "1.7", "Df": "1.0", "material": "IS 2062 E250", "empty_t": "262", "operating_t": "11974", "hydrotest_t": "11713.1", "piles": "No", "improve": "Yes", "_given": "{\"label\": \"Design as issued: calculation and drawing rev 00 (21-12-2026)\", \"method\": \"ringwall_strip\", \"values\": {\"wall_t\": 0.6, \"wall_h\": 2.2, \"footing_b\": 2.25, \"footing_D\": 0.5, \"inner_proj\": 0.825, \"Df\": 1.0, \"pcc_t\": 0.05, \"fck\": 35.0, \"fy\": 500.0, \"cover\": 75.0, \"hoop_bar_dia\": 25.0, \"hoop_bar_count\": 36.0, \"vert_bar_dia\": 20.0, \"vert_spacing\": 150.0, \"bar_dia\": 12.0, \"spacing\": 150.0, \"dist_bar_dia\": 12.0, \"dist_spacing\": 150.0, \"n_anchors\": 32.0, \"anchor_dia\": 48.0, \"bolt_circle\": 27.206, \"anchor_embedment\": 1.35, \"anchor_abrg\": 18926.4, \"sbc_net\": 150.0, \"sbc_basis\": \"improved\", \"improve_beyond\": 2.0, \"improve_depth\": 3.5, \"roof_weight\": 392.9, \"roof_cg\": 20.39, \"steel_gamma\": 80.0, \"bottom_plate_t\": 6.0, \"bottom_plate_dia\": 27.04, \"annular_t\": 6.0, \"empty_t\": 289.8, \"hydrotest_t\": 11739.8, \"wind_moment\": 14848.64, \"wind_shear\": 1190.0, \"seismic_moment_vendor\": 56243.32, \"Av\": 0.0667, \"Ci\": 6.1, \"nu\": 0.4, \"Es\": 20000.0, \"wind_bearing_increase\": 1.25, \"pad_bearing_increase\": 1.25, \"sbc_depth\": 4.5, \"settle_load\": 90420.0, \"uplift_vendor\": 6747.0, \"fill_gamma\": 22.0, \"cc_layer\": 0.11, \"e0_layer\": 0.679, \"sbc_weak\": 109.7, \"sbc_fill\": 842.7, \"sbc_weak_settle\": 82.4, \"sbc_fill_settle\": 377.7, \"fill_phi\": 38.0, \"gamma_soil\": 18.0}, \"shell_courses\": [{\"height_m\": 1.5, \"thickness_mm\": 20, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 18, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 16, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 16, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 14, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 12, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 10, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 8, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 8, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 6, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 6, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 6, \"ca_mm\": 0}, {\"height_m\": 1.5, \"thickness_mm\": 6, \"ca_mm\": 0}, {\"height_m\": 0.5, \"thickness_mm\": 24, \"ca_mm\": 0}], \"sources\": {\"uplift_vendor\": \"A.8.2, total uplift force as per vendor report (tank calculation report)\", \"settle_load\": \"A.9.1, empty load + operating 100% = 90,420 kN (the vendor operating weight in A.1.1 is 117,464.94 kN)\", \"wind_bearing_increase\": \"A.5.1, 25% for wind as per the geotechnical report\", \"pad_bearing_increase\": \"A.9, gross capacity (150 + 18 x 4.5) x 1.25; the sheet does not state the basis of 1.25\", \"sbc_depth\": \"A.9, gross capacity at the bottom of the WMM, 4.5 m\", \"fill_gamma\": \"A.9.3, sand / WMM 22 kN/m3\", \"cc_layer\": \"A.9.3, NBH 04 at 4.5 m\", \"e0_layer\": \"A.9.3, NBH 04 at 4.5 m\", \"sbc_weak\": \"9.4, 11.19 t/m2 (local shear) x 9.81\", \"sbc_fill\": \"9.4, 85.9 t/m2 x 9.81\", \"sbc_weak_settle\": \"9.4, 8.40 t/m2 (settlement criterion) x 9.81\", \"sbc_fill_settle\": \"9.4, 38.5 t/m2 x 9.81\", \"fill_phi\": \"9.4, 38 deg after soil improvement\", \"Es\": \"A.9.2, 20000 kN/m2\"}, \"reference\": \"issued-rev00\", \"tank_id\": \"112-TT-CR-019C&D\"}"}}

# ------------------------------------------------------------------ questions
def questions() -> dict:
    return {
        "cities": [{"name": k, **{x: v[x] for x in ("state", "zone", "vb", "aliases") if x in v}} for k, v in sorted(CITIES.items())],
        "towns": [[t["n"], t["a"], t["s"], t.get("z"), t.get("zb"), t.get("v"), t.get("vb"), t.get("h", [])] for t in towns()],
        "zones": list(ZONE_Z), "wind_speeds": WIND_SPEEDS, "standard_choices": CHOICES,
        "products": list(PRODUCTS), "soils": list(SOILS), "site_classes": list(SITE_FOR_REPORT),
        "materials": list(MATERIALS), "examples": EXAMPLES,
        "items": [
            {"key": "city", "q": "City / nearest town", "kind": "city"},
            {"key": "zone", "q": "Seismic zone (IS 1893 Fig. 1 map)", "kind": "choice", "choices": list(ZONE_Z)},
            {"key": "vb", "q": "Basic wind speed, m/s (IS 875-3 Fig. 1 map)", "kind": "choice",
             "choices": [str(v) for v in WIND_SPEEDS]},
            {"key": "coast", "q": "Within 60 km of a cyclone-prone coast?", "kind": "choice", "choices": ["No", "Yes"],
             "default": "No"},
            {"key": "terrain", "q": "Surroundings", "kind": "choice", "default": "Open country (category 2)",
             "choices": ["Sea coast / flat open land (category 1)", "Open country (category 2)",
                         "Industrial area / suburbs (category 3)", "City centre (category 4)"]},
            {"key": "D", "q": "Tank diameter", "unit": "m", "kind": "number"},
            {"key": "H", "q": "Shell height", "unit": "m", "kind": "number"},
            {"key": "HL", "q": "Maximum liquid height (empty = shell height - 1 m)", "unit": "m", "kind": "number"},
            {"key": "product", "q": "Stored product", "kind": "choice", "choices": list(PRODUCTS), "default": "Water"},
            {"key": "rho", "q": "Product density (only for 'Other')", "unit": "kg/m3", "kind": "number"},
            {"key": "roof", "q": "Roof", "kind": "choice", "choices": ["cone", "dome", "floating"], "default": "cone"},
            {"key": "pressure", "q": "Design internal pressure (empty = atmospheric)", "unit": "kPa", "kind": "number"},
            {"key": "uplift", "q": "Total uplift force as per tender document (empty = pressure x roof area)",
             "unit": "kN", "kind": "number"},
            {"key": "uplift_vendor", "q": "Total uplift force as per vendor report (empty = not given)", "unit": "kN",
             "kind": "number"},
            {"key": "hazard", "q": "Contents", "kind": "choice", "default": "Hazardous / large release (SUG II)",
             "choices": ["Ordinary (SUG I)", "Hazardous / large release (SUG II)", "Essential / toxic (SUG III)"]},
            {"key": "life", "q": "Design life", "kind": "choice", "choices": ["50 years", "100 years"],
             "default": "100 years"},
            {"key": "report", "q": "Do you have a soil report?", "kind": "choice", "choices": ["No", "Yes"],
             "default": "No"},
            {"key": "soil", "q": "Soil at founding level (no report)", "kind": "choice", "choices": list(SOILS)},
            {"key": "sbc", "q": "Net safe bearing capacity from the report", "unit": "kPa", "kind": "number"},
            {"key": "es", "q": "Soil elastic modulus from the report", "unit": "kPa", "kind": "number"},
            {"key": "site", "q": "Soil stiffness (report)", "kind": "choice", "choices": list(SITE_FOR_REPORT)},
            {"key": "improve", "q": "Can the ground under the tank be improved (stone columns, preloading, etc.)?",
             "kind": "choice", "choices": ["Yes", "No"], "default": "Yes"},
            {"key": "gwt", "q": "Groundwater", "kind": "choice", "default": "Shallow (at ground level)",
             "choices": ["Shallow (at ground level)", "Deep (more than 5 m down)"]},
            {"key": "pad", "q": "Top of tank pad above ground", "unit": "m", "kind": "number", "default": 1.0},
            {"key": "Df", "q": "Founding depth below ground", "unit": "m", "kind": "number", "default": 1.0},
            {"key": "material", "q": "Shell steel (used only if vendor weights are empty)", "kind": "choice",
             "choices": list(MATERIALS), "default": "IS 2062 E250"},
            {"key": "empty_t", "q": "Vendor empty weight (optional)", "unit": "t", "kind": "number"},
            {"key": "operating_t", "q": "Vendor operating weight (optional)", "unit": "t", "kind": "number"},
            {"key": "hydrotest_t", "q": "Vendor hydrotest weight (optional)", "unit": "t", "kind": "number"},
            {"key": "piles", "q": "Pile data available? (else piled options are skipped)", "kind": "choice",
             "choices": ["No", "Yes"], "default": "No"},
            {"key": "pile_dia", "q": "Pile diameter", "unit": "m", "kind": "number"},
            {"key": "pile_length", "q": "Pile length", "unit": "m", "kind": "number"},
            {"key": "pile_comp", "q": "Safe compression per pile", "unit": "kN", "kind": "number"},
            {"key": "pile_tension", "q": "Safe tension per pile", "unit": "kN", "kind": "number"},
            {"key": "pile_lateral", "q": "Safe lateral load per pile", "unit": "kN", "kind": "number"},
            {"key": "pile_settlement", "q": "Pile settlement at safe load", "unit": "mm", "kind": "number"},
            {"key": "objective", "q": "What should the design search keep lowest?", "kind": "choice",
             "choices": list(OBJECTIVES.values()), "default": OBJECTIVES["cost"]},
        ] + [{"key": k, "q": v["label"], "unit": v["unit"], "kind": "number", "group": "rates",
              "default": v["value"], "source": v["source"], "note": v["note"]} for k, v in suggested(30.0).items()],
    }


# ------------------------------------------------------------------ build
def _num(a: dict, k: str) -> Optional[float]:
    v = a.get(k)
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def build(answers: dict) -> tuple[DesignInput, list[dict], list[str]]:
    """Answers -> design input. Returns (input, defaults table, notes)."""
    import json as _json
    a = dict(answers)
    ov = a.pop("_overrides", None) or {}
    if isinstance(ov, str):
        ov = _json.loads(ov or "{}")
    # values the user changed in "Values used": the ones that are answers go back through the answers so that every
    # value derived from them is recalculated; the rest replace the default where it is set (see put)
    for k, ans in (("D", "D"), ("H_shell", "H"), ("HL", "HL"), ("design_pressure", "pressure"), ("uplift_mds", "uplift"),
                   ("uplift_vendor", "uplift_vendor"), ("Vb", "vb"), ("seismic_zone", "zone"), ("gwt_depth", "gwt_depth"), ("Df", "Df"),
                   ("empty_t", "empty_t"), ("operating_t", "operating_t"), ("hydrotest_t", "hydrotest_t")):
        if k in ov:
            a[ans] = str(ov[k])
    if "rho" in ov:
        a["product"], a["rho"] = "Other (enter density)", str(ov["rho"])
    if "roof_type" in ov:
        a["roof"] = str(ov["roof_type"])
    out: dict[str, dict] = {}
    table: list[dict] = []
    notes: list[str] = []
    answer_keys = {"D", "H_shell", "HL", "design_pressure", "uplift_mds", "uplift_vendor", "Vb", "seismic_zone", "gwt_depth", "Df",
                   "empty_t", "operating_t", "hydrotest_t", "rho", "roof_type"}

    def put(k: str, v, basis: str, group: str, label: Optional[str] = None, unit: str = ""):
        if k in ov and k not in answer_keys:
            nv = ov[k]
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nv = float(nv)
            if nv != v:
                basis = f"changed by you (default {v:g}: {basis})" if isinstance(v, (int, float)) else \
                    f"changed by you (default {v}: {basis})"
                v = nv
        elif k in ov and k in answer_keys and not basis.startswith("your answer"):
            basis = "changed by you"
        out[k] = {"value": v, "verified": False, "source": f"Quick start: {basis}"}
        row = {"group": group, "key": k, "label": label or k, "value": v, "unit": unit, "basis": basis}
        row["standard"] = classify(k, basis)
        if k in CHOICE_OF:
            row["choice"] = CHOICE_OF[k]
        table.append(row)
        return v

    # ---- site
    city = (a.get("city") or "").strip()
    c = CITIES.get(city) or next((v for k, v in CITIES.items()
                                  if city.split(",")[0].strip().lower() in [k.lower()] + [x.lower() for x in v.get("aliases", [])]
                                  and ("," not in city or city.split(",")[1].strip().lower() == v["state"].lower())), {})
    t = None if c else find_town(city)
    zone_basis = vb_basis = ""
    if a.get("zone"):
        zone, zone_basis = a["zone"], "your answer (IS 1893 zone map)"
    elif c.get("zone"):
        zone, zone_basis = c["zone"], "IS 1893 (Part 1):2016 town list"
    elif t and t.get("z"):
        zone = t["z"]
        zone_basis = ("IS 1893 (Part 1):2016 town list" if t["zb"] == "list" else
                      "IS 1893 zone map at the town's location (higher zone taken within 30 km of a zone boundary)"
                      if t["zb"] == "map" else "higher zone of a listed IS 1893 town within 50 km")
    else:
        zone = None
    if _num(a, "vb"):
        vb, vb_basis = _num(a, "vb"), "your answer (IS 875-3 Fig. 1)"
    elif c.get("vb"):
        vb, vb_basis = c["vb"], f"IS 875-3 Annex A (Amd. 2, 2020): {city}"
    elif t and t.get("v") and t.get("vb") == "list":
        vb, vb_basis = t["v"], f"IS 875-3 Annex A (Amd. 2, 2020): {t['a']}"
    elif t and t.get("v"):
        hints = ", ".join(f"{h[0]} {h[1]} m/s at {h[2]} km" for h in t.get("h", []))
        vb, vb_basis = t["v"], (f"ESTIMATE, to be confirmed on IS 875-3 Fig. 1: highest Annex A value within 300 km "
                                f"({hints})")
    else:
        vb = None
    if not zone:
        raise ValueError(f"{city or 'This site'} is not found: pick the seismic zone from the IS 1893 zone map")
    if not vb:
        raise ValueError(f"{city or 'This site'} has no wind speed: pick the basic wind speed from IS 875-3 Fig. 1")
    Z = ZONE_Z[zone]
    D, H = _num(a, "D"), _num(a, "H")
    if not D or not H:
        raise ValueError("Give the tank diameter and shell height")
    HL = _num(a, "HL") or max(H - 1.0, 0.5 * H)
    prod = a.get("product") or "Water"
    rho = _num(a, "rho") if PRODUCTS.get(prod) is None else PRODUCTS[prod]
    if not rho:
        raise ValueError("Give the product density")
    G = rho / 1000.0
    roof = a.get("roof") or "cone"
    p = _num(a, "pressure") or 0.0
    hazard = a.get("hazard") or "Hazardous / large release (SUG II)"
    sug = "III" if "III" in hazard else "II" if "II" in hazard else "I"
    I = IMPORTANCE[sug]
    report = (a.get("report") or "No") == "Yes"

    T = "Tank and loads"
    put("D", D, "your answer", T, "Tank diameter", "m")
    put("H_shell", H, "your answer", T, "Shell height", "m")
    put("HL", HL, "your answer" if _num(a, "HL") else "shell height - 1 m (freeboard)", T, "Maximum liquid height", "m")
    put("rho", rho, "your answer" if PRODUCTS.get(prod) is None else f"typical density of {prod.lower()}; enter the "
        "data-sheet value", T, "Product density", "kg/m3")
    put("HL_hydro", HL, "API 650 7.3.6: hydrotest to the design liquid level", T, "Hydrotest water height", "m")
    put("design_pressure", p, "your answer" if _num(a, "pressure") else "atmospheric tank", T, "Design internal pressure", "kPa")
    if _num(a, "uplift") is not None:
        put("uplift_mds", _num(a, "uplift"), "tender document (your answer)", T,
            "Total uplift force as per tender document", "kN")
    else:
        put("uplift_mds", round(p * math.pi * D * D / 4, 1), "internal pressure x roof area (no tender uplift given)", T,
            "Total uplift force as per tender document", "kN")
    if _num(a, "uplift_vendor") is not None:
        put("uplift_vendor", _num(a, "uplift_vendor"), "vendor report (your answer); the higher of this and the tender "
            "value is used in the uplift checks", T, "Total uplift force as per vendor report", "kN")
    put("roof_type", roof, "your answer", T, "Roof type")
    put("steel_gamma", round(7850 * G_ACC / 1000, 2), "IS 800:2007 2.2.4.1 unit mass of steel 7850 kg/m3 x g", T,
        "Steel unit weight", "kN/m3")
    put("E_steel", 200000.0, "IS 800:2007 2.2.4.1 modulus of elasticity of steel", T, "Steel modulus", "MPa")
    mat = a.get("material") or "IS 2062 E250"
    Fy = MATERIALS[mat][0]
    courses = shell_courses(D, H, HL, G, mat)
    put("shell_ca", 0.0, "no corrosion allowance unless the vendor gives one", T, "Shell corrosion allowance", "mm")
    put("gamma_w", 9.81, "1000 kg/m3 x g (hydrotest water, buoyancy)", T, "Unit weight of water", "kN/m3")
    put("bottom_plate_t", 6.0, "API 650 5.4.1 minimum bottom plate", T, "Bottom plate thickness", "mm")
    put("bottom_plate_dia", round(D + 0.1, 3), "50 mm projection beyond the shell", T, "Bottom plate diameter", "m")
    put("annular_t", 6.0, "taken equal to the bottom plate (conservative for anchorage)", T,
        "Plate thickness under the shell", "mm")
    put("annular_Fy", Fy, f"{mat} yield strength", T, "Annular plate yield strength", "MPa")
    gs = 7850 * G_ACC / 1000
    if roof == "floating":
        Wr, rise = 1.0, 0.0
        roof_note = "floating roof rides on the product, not on the shell"
        put("roof_slope", 0.0, "floating roof", T, "Roof slope")
    else:
        slope = 1 / 16 if roof == "cone" else 0.0
        rise = D / 2 * slope if roof == "cone" else 0.134 * D
        area = math.pi * (D / 2) * math.hypot(D / 2, rise) if roof == "cone" else math.pi * ((D / 2) ** 2 + rise ** 2)
        put("roof_plate_t", 5.0, "API 650 5.10.2.2 minimum roof plate", T, "Roof plate thickness", "mm")
        put("crown_dia", 0.0, "no crown opening deducted", T, "Clear diameter at top for crown plate", "m")
        tr, cd = out["roof_plate_t"]["value"], out["crown_dia"]["value"]
        if cd > 0:
            area *= max(1 - (cd / D) ** 2, 0.0)
        Wr = area * tr / 1000 * gs
        roof_note = (f"{tr:g} mm roof plates" + (f" less the {cd:g} m crown opening" if cd > 0 else "")
                     + "; roof structure not included: enter the vendor roof weight")
        put("roof_slope", round(slope, 4), "API 650 5.10.4.1 supported cone roof 1:16" if roof == "cone" else
            "dome (slope not used)", T, "Roof slope")
    put("roof_weight", round(Wr, 1), roof_note, T, "Roof weight", "kN")
    put("roof_cg", round(H + rise / 3, 2), "shell height + roof rise / 3", T, "Roof centre of gravity", "m")
    shell_kN = sum(math.pi * D * r["height_m"] * r["thickness_mm"] / 1000 * gs for r in courses)
    bottom_kN = math.pi / 4 * (D + 0.1) ** 2 * 0.006 * gs
    empty_est = (shell_kN + bottom_kN + Wr) * 1000 / G_ACC / 1000
    prod_t = math.pi / 4 * D * D * HL * rho / 1000
    water_t = math.pi / 4 * D * D * HL * 1.0
    for k, est, lab in (("empty_t", empty_est, "Empty weight"), ("operating_t", empty_est + prod_t, "Operating weight"),
                        ("hydrotest_t", empty_est + water_t, "Hydrotest weight")):
        v = _num(a, k)
        put(k, round(v if v else est, 1), "vendor (your answer)" if v else
            "estimate: shell by the API 650 one-foot method + bottom + roof plates (+ liquid)", T, lab, "t")
    if not _num(a, "empty_t"):
        notes.append(f"Tank weights are estimates (shell {shell_kN:.0f} kN, bottom {bottom_kN:.0f} kN, roof {Wr:.0f} kN). "
                     "Use the vendor's weights when available.")

    # ---- seismic
    S = "Seismic and wind"
    site = SITE_FOR_REPORT.get(a.get("site") or "", "D") if report else SOILS.get(a.get("soil") or "", {}).get("site", "D")
    put("seismic_zone", zone, zone_basis, S, "Seismic zone")
    put("seis_Z", Z, f"IS 1893-1:2016 Table 3, zone {zone}", S, "Zone factor Z")
    put("seis_I", I, f"importance factor for SUG {sug} (API 650 Table E-5)", S, "Importance factor I")
    put("seis_Rwi", 4.0, "API 650 Table E-4, mechanically anchored", S, "Force reduction Rwi (impulsive)")
    put("seis_Rwc", 2.0, "API 650 Table E-4", S, "Force reduction Rwc (convective)")
    put("seis_Q", 1.0, "API 650 E.4.6.1 (sites outside the USA)", S, "Scaling factor Q")
    put("seis_K", 1.5, "API 650 E.2.2, 5% to 0.5% damping", S, "Damping adjustment K")
    put("seis_TL", 4.0, "API 650 E.4.6.1 (sites outside the USA)", S, "Long-period transition TL", "s")
    put("seis_So_f", 1.0, "So = Sp (E.4.3: So = 0.4 Ss)", S, "Sa/g at T = 0")
    put("seis_Ss_f", 2.5, "Ss = 2.5 Sp (API 650 E.4.3)", S, "Sa/g at T = 0.2 s")
    put("seis_S1_f", 1.25, "S1 = 1.25 Sp (API 650 E.4.3)", S, "Sa/g at T = 1 s")
    Z, I = out["seis_Z"]["value"], out["seis_I"]["value"]
    pv = {k: out[f"seis_{k}"]["value"] for k in ("Rwi", "Rwc", "Q", "K", "TL", "So_f", "Ss_f", "S1_f")}
    for k in ("Fa", "Fv"):
        if f"seis_{k}" in ov:
            pv[k] = float(ov[f"seis_{k}"])
    s = seismic(Z, site, I, D, HL, anchored=True, p=pv)
    put("seis_Fa", round(s["Fa"], 3), f"API 650 Table E-1, site class {site}, Ss = {s['Ss']:.3f}", S, "Site coefficient Fa")
    put("seis_Fv", round(s["Fv"], 3), f"API 650 Table E-2, site class {site}, S1 = {s['S1']:.3f}", S, "Site coefficient Fv")
    put("Ai", round(s["Ai"], 4), f"API 650 E.4.6.1: 2.5 Q Fa So I/Rwi; zone {zone} Z = {Z} (IS 1893-1:2016), "
        f"design-level Sp = Z/2 = {s['Sp']:.3f} (IS 1893-1 6.4.2), "
        f"Ss = {s['Ss']:.3f}, S1 = {s['S1']:.3f}, So = {s['So']:.3f}, site class {site} Fa = {s['Fa']:.2f}, "
        f"I = {I}, Rwi = {s['Rwi']}, Q = {pv['Q']:g}", S, "Impulsive acceleration Ai")
    put("Ac", round(s["Ac"], 4), f"API 650 E.4.6.1: Tc = {s['Tc']:.2f} s, Ts = {s['Ts']:.2f} s, TL = {pv['TL']:g} s, "
        f"K = {pv['K']:g}, Fv = {s['Fv']:.2f}, Rwc = {s['Rwc']:g}", S, "Convective acceleration Ac")
    put("Av", 0.0, "API 650 E.6.1.3: vertical acceleration only when specified by the purchaser", S, "Vertical acceleration Av")
    notes.append(f"Seismic: zone {zone} Z = {Z} is the MCE zone factor; API 650 E.4.3 needs the design-level peak ground "
                 f"acceleration, Sp = Z/2 = {Z / 2:g} (IS 1893-1:2016 6.4.2). Ai is taken on the constant-acceleration "
                 "plateau, the usual case for steel tanks.")
    life100 = (a.get("life") or "100 years").startswith("100")
    k1 = K1_100[int(vb)] if life100 else 1.0
    cat = {"1": 1, "2": 2, "3": 3, "4": 4}[next(ch for ch in (a.get("terrain") or "category 2") if ch.isdigit())] \
        if a.get("terrain") else 2
    put("Vb", float(vb), vb_basis, S, "Basic wind speed", "m/s")
    if vb_basis.startswith("ESTIMATE"):
        notes.append(f"Basic wind speed {vb:g} m/s is an estimate for {city}: confirm it on the IS 875-3 Fig. 1 map.")
    put("k1", k1, f"IS 875-3 Table 1, {'100' if life100 else '50'}-year design life", S, "Risk coefficient k1")
    put("k2", round(k2_at(cat, H), 3), f"IS 875-3 Table 2, terrain category {cat} at {H:g} m", S, "Terrain factor k2")
    put("k3", 1.0, "flat site (IS 875-3 6.3.3, slope < 3 deg)", S, "Topography factor k3")
    coast = (a.get("coast") or "No") == "Yes"
    put("k4", 1.15 if coast else 1.0, "IS 875-3 6.3.4: industrial structure in a cyclonic region" if coast else
        "IS 875-3 6.3.4: not in a cyclonic region", S, "Cyclonic factor k4")
    for k, lab in (("Kd", "Directionality factor Kd"), ("Ka", "Area averaging factor Ka"), ("Kc", "Combination factor Kc")):
        put(k, 1.0, "IS 875-3:2015 factor taken as 1.0 (no reduction, conservative)", S, lab)
    put("Cf", 0.8, "force coefficient for a short cylinder as used in the project workbook (confirm with IS 875-3 Table 25)",
        S, "Force coefficient Cf")

    # ---- soil
    O = "Soil"
    if _num(a, "gwt_depth") is not None:
        gwt = _num(a, "gwt_depth")
        put("gwt_depth", gwt, "your answer (from your document)", O, "Groundwater depth", "m")
    else:
        gwt = 0.0 if (a.get("gwt") or "Shallow").startswith("Shallow") else 10.0
        put("gwt_depth", gwt, "your answer" + (" (water at ground level)" if gwt == 0 else " (deep)"), O,
            "Groundwater depth", "m")
    if report:
        sbc, es = _num(a, "sbc"), _num(a, "es")
        if not sbc or not es:
            raise ValueError("Give the SBC and the soil modulus from the report, or answer 'No' to the soil report")
        put("sbc_net", sbc, "soil report (your answer)", O, "Net safe bearing capacity", "kPa")
        put("sbc_basis", "soil report", "your soil investigation report; IS 6403 cross-check when c and phi are given", O, "SBC basis")
        put("Es", es, "soil report (your answer)", O, "Soil elastic modulus", "kPa")
        put("nu", 0.35, "typical soil Poisson's ratio", O, "Poisson's ratio")
        put("gamma_soil", 18.0, "typical", O, "Soil unit weight", "kN/m3")
        put("gamma_sat", 20.0, "typical", O, "Saturated unit weight", "kN/m3")
    else:
        sname = a.get("soil")
        if sname not in SOILS:
            raise ValueError("Pick the soil type at founding level")
        sd = SOILS[sname]
        sbc = sd["sbc"] * (0.5 if (not sd["cohesive"] and gwt == 0.0) else 1.0)
        put("sbc_net", sbc, f"IS 1904:1986 Table 1 presumptive value for {sname.lower()}"
            + (", halved for water at the bearing level (Table 1 note)" if sbc < sd["sbc"] else ""), O,
            "Net safe bearing capacity", "kPa")
        put("sbc_basis", "presumptive (IS 1904)", "no soil report", O, "SBC basis")
        put("soil_type", sd["kind"], "your answer", O, "Soil type")
        put("Es", round(sd["es"]), "lower bound of the typical range, USACE EM 1110-1-1904 Table D-3", O,
            "Soil elastic modulus", "kPa")
        put("nu", sd["nu"], "typical for the soil type", O, "Poisson's ratio")
        put("gamma_soil", float(sd["g"]), "typical for the soil type", O, "Soil unit weight", "kN/m3")
        put("gamma_sat", float(sd["g"] + 1), "typical for the soil type", O, "Saturated unit weight", "kN/m3")
        notes.append("Soil values are presumptive (no soil report). Get a soil investigation (IS 1892) before "
                     "construction; bearing and settlement must be confirmed.")
        if sd["cohesive"]:
            notes.append("Clay: long-term consolidation settlement is not estimated without laboratory tests "
                         "(Cc, e0) and can be larger than the immediate settlement shown.")
    soil_name = ("Soil from the report" if report else a.get("soil", "Soil"))
    put("mu", 0.4, "API 650 E.7.6 friction coefficient for sliding", O, "Base friction coefficient")

    # ---- build
    B = "Levels, materials and anchors"
    Df = _num(a, "Df") or 1.0
    pad = _num(a, "pad") if _num(a, "pad") is not None else 1.0
    put("Df", Df, "your answer" if _num(a, "Df") else "typical founding depth", B, "Founding depth", "m")
    put("pad_Df", Df, "tank pad founded at the same depth", B, "Tank pad founding depth", "m")
    fck_v = put("fck", 30.0, "M30 (IS 456 Table 5, severe exposure)", B, "Concrete grade fck", "MPa")
    put("fy", 500.0, "Fe 500 (IS 1786)", B, "Reinforcement fy", "MPa")
    put("cover", 50.0, "IS 456 26.4.2.2: footings minimum 50 mm", B, "Clear cover", "mm")
    put("gamma_c", 25.0, "IS 875 Part 1 reinforced concrete", B, "Concrete unit weight", "kN/m3")
    put("nu_c", 0.2, "typical for concrete", B, "Concrete Poisson's ratio")
    put("backfill_phi", 30.0, "compacted granular backfill", B, "Backfill friction angle", "deg")
    phb = out["backfill_phi"]["value"]
    put("K_lateral", round(1 - math.sin(math.radians(phb)), 4), f"at-rest pressure coefficient 1 - sin {phb:g} deg",
        B, "Lateral pressure coefficient")
    put("rw_tension_basis", "uncracked (IS 3370)", "IS 3370 liquid-retaining practice", B, "Ringwall hoop basis")
    if float(fck_v) in SIGMA_CT:
        put("sigma_ct_allow", SIGMA_CT[float(fck_v)], f"IS 3370-2 Table 1, M{float(fck_v):g} direct tension", B,
            "Permissible direct tension", "MPa")
    else:
        put("sigma_ct_allow", SIGMA_CT[40.0], f"IS 3370-2 Table 1 value for M40 (the table stops at M40; M{float(fck_v):g} "
            "taken as M40)", B, "Permissible direct tension", "MPa")
    put("bolt_circle", round(D + 0.3, 3), "anchor chairs 150 mm outside the shell", B, "Anchor bolt circle", "m")
    put("n_anchors", float(STANDARD_ANCHORS), f"company standard: {STANDARD_ANCHORS} anchor bolts per tank (fixed)", B,
        "Number of anchor bolts", "nos")
    da = float(put("anchor_dia", 48.0, "M48 anchor bolts (size may be increased; confirm with the tank vendor)", B,
                   "Anchor bolt diameter", "mm"))
    afy = float(put("anchor_fy", 250.0, "anchor bolts IS 2062 E250", B, "Anchor bolt yield strength", "MPa"))
    put("anchor_fu", 410.0, "anchor bolts IS 2062 E250", B, "Anchor bolt tensile strength", "MPa")
    Ar = root_area(da)
    if Ar is None:
        raise ValueError(f"Anchor bolt diameter {da:g} mm is not a standard metric size (M20 to M64): pick a standard size")
    put("anchor_allow", round(anchor_allow_api(da, afy), 1), f"API 650 Table 5.21: 0.8 Fy x root area "
        f"({Ar:.0f} mm2 for M{da:g}), Fy {afy:g} MPa bolts", B, "Allowable tension per anchor", "kN")
    put("concrete_condition", "cracked", "ACI 318 17.6.2.5 default (conservative)", B, "Concrete at anchors")
    put("lf_anchor", 1.43, "API 650 Annex E forces are allowable-stress level: x 1/0.7 to strength level for ACI 318",
        B, "Anchor load factor for ACI 318")
    put("pcc_t", 0.1, "100 mm PCC blinding", B, "PCC thickness", "m")
    put("pcc_offset", 0.1, "100 mm beyond the concrete", B, "PCC projection", "m")
    put("work_space", 0.6, "600 mm working space", B, "Excavation working space", "m")
    put("lap_percent", 5.0, "lap allowance on circumferential bars", B, "Lap allowance", "%")

    C = "Criteria"
    put("limit_centre", 150.0, "project tender limit (C215-000-81-41-EDB-0001 cl. 4.1)", C, "Settlement limit, centre", "mm")
    put("limit_edge", 40.0, "project tender limit (C215-000-81-41-EDB-0001 cl. 4.1)", C, "Settlement limit, edge", "mm")
    put("limit_diff", round(D, 1), "D / 1000 (in mm with D in m), project tender", C, "Differential limit", "mm")
    put("lf_static", 1.5, "IS 456 Table 18 (DL + LL)", C, "Load factor DL + LL")
    put("lf_seismic", 1.2, "IS 456 Table 18 (DL + LL + EL)", C, "Load factor DL + LL + EL")
    eqt = EQ_FOR_REPORT.get(a.get("site") or "", "C") if report else SOILS[a["soil"]]["eq"]
    put("seismic_bearing_increase", EQ_INCREASE[eqt], f"IS 1893 (Part 1):2016 Table 1, soil type {eqt} "
        f"({ {'A': 'rock / hard', 'B': 'medium / stiff', 'C': 'soft'}[eqt]} soil)", C, "Bearing increase, seismic")
    put("hydro_bearing_increase", 1.0, "no increase", C, "Bearing increase, hydrotest")
    put("fs_bearing", 2.5, "IS 6403 usual factor of safety", C, "Factor of safety on bearing")
    put("fs_overturning", 2.0, "API 650 E.6.2.3", C, "Required overturning ratio")
    put("fs_uplift", 1.0, "weight at least equal to the design uplift", C, "Required factor against uplift")
    put("fs_wind_sliding", 1.5, "usual factor against sliding", C, "Required factor against wind sliding")

    if (a.get("piles") or "No") == "Yes":
        Pg = "Piles"
        for k, lab, unit in (("pile_dia", "Pile diameter", "m"), ("pile_length", "Pile length", "m"),
                             ("pile_comp", "Safe compression per pile", "kN"),
                             ("pile_tension", "Safe tension per pile", "kN"),
                             ("pile_lateral", "Safe lateral load per pile", "kN"),
                             ("pile_settlement", "Pile settlement at safe load", "mm")):
            v = _num(a, k)
            if v is None:
                raise ValueError(f"Give the {lab.lower()} (or answer 'No' to pile data)")
            put(k, v, "your answer (geotech / load test)", Pg, lab, unit)
        put("pile_increase", 1.0, "no increase", Pg, "Pile capacity increase")

    # ---- cost rates: your rate if given, else the suggested rate with its source, else left empty
    sug = suggested(float(fck_v))
    for k, sv in sug.items():
        v = _num(a, k)
        if v is not None:
            put(k, v, "your rate", "Cost", sv["label"], sv["unit"])
        elif sv["value"] is not None:
            put(k, sv["value"], f"suggested rate, {sv['source']}", "Cost", sv["label"], sv["unit"])
    if _num(a, "rate_rcc") is None and sug["rate_rcc"]["value"] is not None:
        notes.append("Cost: the suggested concrete rate excludes formwork; enter your own rates for a tender estimate.")

    # other values the user entered in "Values used" (vendor uplift, vendor seismic shear, bar sizes ...)
    from .schema import FIELDS as _F
    _known = {f.key for f in _F}
    for k, v in ov.items():
        if k in out or k in answer_keys or k not in _known or v in (None, ""):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            pass
        out[k] = {"value": v, "verified": False, "source": "Quick start: entered by you"}
    d = {"meta": {"project_name": a.get("project") or "New tank", "project_number": "", "tank_id": a.get("tank") or "TK-01",
                  "revision": "Quick start", "method": "ringwall_strip",
                  "method_notes": f"Quick start for {city or 'site'}: zone {zone}, Vb {vb:g} m/s, D {D:g} m x H {H:g} m.",
                  "limits": {"footing_D": {"allowed": True, "max": round(max(Df - 0.1, 0.4), 2)},
                             "n_anchors": {"allowed": False, "note": f"company standard {STANDARD_ANCHORS} bolts"},
                             "anchor_dia": {"allowed": True, "min": 24.0, "max": 64.0}}},
         "values": out,
         "shell_courses": {"rows": courses, "verified": False,
                           "source": f"Quick start: API 650 one-foot method, {mat}, 2.5 m courses, CA 0"},
         "soil_layers": {"rows": [{"name": soil_name, "thickness_m": round(2 * D, 2), "gamma": out["gamma_soil"]["value"],
                                   "gamma_sat": out["gamma_sat"]["value"], "compressible": 0, "Cc": "", "Cr": "", "e0": "",
                                   "sigma_p": "", "Es": out["Es"]["value"], "nu": out["nu"]["value"]}],
                         "verified": False,
                         "source": "Quick start: one elastic layer to a depth of 2 x tank diameter (zone stressed by the "
                                   "tank), with the soil modulus above; consolidation of clay not included"}}
    inp = DesignInput.model_validate(d)
    return inp, table, notes


def redesign(answers: dict, overrides: dict, objective: Optional[str] = None, reserve: Optional[float] = None) -> dict:
    """Quick start again with values the user changed in "Values used", and optionally a safety reserve (%)."""
    return quickstart({**answers, "_overrides": overrides, **({"_reserve": str(reserve)} if reserve else {})}, objective)


def rebuild(answers: dict, overrides: dict) -> dict:
    """Only the input and the values table for changed values (no sizing): for re-checking the current design."""
    try:
        inp, table, notes = build({**answers, "_overrides": overrides})
    except (ValueError, KeyError) as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "input": inp.model_dump(), "defaults": table, "notes": notes}


def quickstart(answers: dict, objective: Optional[str] = None) -> dict:
    if objective is None:
        objective = next((k for k, v in OBJECTIVES.items() if v == answers.get("objective")), "cost")
    try:
        inp, table, notes = build(answers)
    except (ValueError, KeyError) as e:
        return {"ok": False, "message": str(e)}
    top = _num(answers, "pad")
    reserve = _num(answers, "_reserve")
    adv = advise(inp, 1.0 if top is None else top, objective, improvement=(answers.get("improve") or "Yes") == "Yes",
                 reserve_pct=reserve or None)
    ovr = answers.get("_overrides") or {}
    if isinstance(ovr, str):
        ovr = json.loads(ovr or "{}")
    given = _given_option(inp, answers.get("_given"), ovr)
    if given:
        adv["options"] = [given] + list(adv.get("options", []))
    safe = [o for o in adv.get("options", []) if o["status"] in ("safe", "tank", "improve")]
    chosen = given["input"] if given else (safe[0]["input"] if safe else inp.model_dump())
    from .improvement import guide_for
    for o in adv.get("options", []):
        g = guide_for(o)
        if g:
            o["guide"] = g
    return {"ok": True, "input": inp.model_dump(), "chosen_input": chosen, "defaults": table, "notes": notes,
            "advice": adv}



def _given_option(inp, given, ov: Optional[dict] = None) -> Optional[dict]:
    """A design given with fixed sizes (an issued calculation and drawing): checked exactly as given, not resized."""
    if not given:
        return None
    if isinstance(given, str):
        given = json.loads(given)
    from .schema import METHODS
    from .run import FieldValue, run_checks
    from .advisor import _fixes
    d = inp.model_copy(deep=True)
    d.meta.method = given.get("method") or d.meta.method
    for k, v in (given.get("values") or {}).items():
        src = (given.get("sources") or {}).get(k)
        if ov and k in ov:                                      # changed by the user in "Values used"
            d.values[k] = FieldValue(value=ov[k], verified=False, source=f"Changed by you (as issued {v})")
            continue
        d.values[k] = FieldValue(value=v, verified=False, source=given.get("label", "Design as given")
                                 + (f": {src}" if src else ""))
    for k, v in (ov or {}).items():                             # other inputs the user set
        if k not in (given.get("values") or {}) and k not in d.values:
            d.values[k] = FieldValue(value=v, verified=False, source="Changed by you (Values used)")
    if given.get("shell_courses"):
        from .run import TableValue
        d.shell_courses = TableValue(rows=given["shell_courses"], verified=False,
                                     source=given.get("label", "Design as given"))
    if given.get("reference"):
        d.meta.reference = given["reference"]
    if given.get("tank_id"):
        d.meta.tank_id = given["tank_id"]
    checks = run_checks(d)
    fails = [c for c in checks if c.status.value == "FAIL"]
    label = next((m.label for m in METHODS if m.key == d.meta.method), d.meta.method)
    return {"method": d.meta.method, "label": f"{label}: {given.get('label', 'design as given')}", "given": True,
            "status": "safe" if not fails else "no",
            "headline": ("Every check passes as issued." if not fails else
                         f"As issued, {len(fails)} check{'s' if len(fails) != 1 else ''} fail: the fixes below give the "
                         f"exact values that pass."),
            "reasons": [f"{c.name}: {c.demand:.4g} vs {c.capacity:.4g} {c.unit}" for c in fails if c.demand is not None][:12],
            "counts": {st: sum(1 for c in checks if c.status.value == st) for st in ("PASS", "FAIL", "NOT_CHECKED")},
            "input": d.model_dump(), "fixes": _fixes(d) if fails else []}
