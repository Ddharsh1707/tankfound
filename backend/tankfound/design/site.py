"""Site defaults from the city: wind (IS 875-3:2015) and seismic (IS 1893-1:2016 zone -> API 650 Annex E).

City values are the code's own lists, not estimates:
  * basic wind speed Vb - IS 875 (Part 3):2015 Annex A;
  * seismic zone - BIS list of important towns by zone (IS 1893 Part 1), zone factor Z from IS 1893-1 Table 3.
Only cities that appear in both lists are offered. For any other site choose "Other" and enter Vb and Z
from the code maps.

Seismic coefficients follow API 650 E.4.6.1 with IS 1893 spectral values, the method the project workbook
CAL-003 uses:  So = Z, Ss = 2.5 Z, S1 = Z (Sa/g at 1 s for the soil type),
  SDS = Q Fa Ss,  SD1 = Q Fv S1,  Ai = SDS I / Rwi (>= 0.007),
  Tc <= TL: Ac = K SD1 (1/Tc) I / Rwc;  Tc > TL: Ac = K SD1 (TL / Tc^2) I / Rwc;  Ac <= Ai.
Every clause used here is listed as unverified until checked against the licensed editions.
"""
from __future__ import annotations

import math
from typing import Optional

SOURCE_VB = "IS 875 (Part 3):2015 Annex A"
SOURCE_Z = "IS 1893 (Part 1) list of towns by zone; Z from Table 3"

ZONE_Z = {"II": 0.10, "III": 0.16, "IV": 0.24, "V": 0.36}

# city: (Vb m/s, zone)
CITIES: dict[str, tuple[float, str]] = {
    "Agra": (47, "III"), "Ahmedabad": (39, "III"), "Ajmer": (47, "II"), "Almora": (47, "IV"), "Amritsar": (47, "IV"),
    "Asansol": (47, "III"), "Aurangabad": (39, "II"), "Bahraich": (47, "IV"), "Barauni": (47, "IV"),
    "Bareilly": (47, "III"), "Bengaluru": (33, "II"), "Bhatinda": (47, "III"), "Bhilai": (39, "II"), "Bhopal": (39, "II"),
    "Bhubaneswar": (50, "III"), "Bhuj": (50, "V"), "Bikaner": (47, "III"), "Bokaro": (47, "III"),
    "Chandigarh": (47, "IV"), "Chennai": (50, "III"), "Coimbatore": (39, "III"), "Cuttack": (50, "III"),
    "Darbhanga": (55, "V"), "Darjeeling": (47, "IV"), "Dehradun": (47, "IV"), "Delhi": (47, "IV"),
    "Durgapur": (47, "III"), "Gangtok": (47, "IV"), "Gaya": (39, "III"), "Gorakhpur": (47, "IV"),
    "Guwahati": (50, "V"), "Hyderabad": (44, "II"), "Imphal": (47, "V"), "Jabalpur": (47, "III"), "Jaipur": (47, "II"),
    "Jamshedpur": (47, "II"), "Jhansi": (47, "II"), "Jodhpur": (47, "II"), "Kanpur": (47, "III"), "Kohima": (44, "V"),
    "Kolkata": (50, "III"), "Kozhikode (Calicut)": (39, "III"), "Kurnool": (39, "II"), "Lucknow": (47, "III"),
    "Ludhiana": (47, "IV"), "Madurai": (39, "II"), "Mandi": (39, "V"), "Mangalore": (39, "III"), "Moradabad": (47, "IV"),
    "Mumbai": (44, "III"), "Mysore": (33, "II"), "Nagpur": (44, "II"), "Nainital": (47, "IV"), "Nashik": (39, "III"),
    "Nellore": (50, "III"), "Panaji": (39, "III"), "Patiala": (47, "III"), "Patna": (47, "IV"), "Puducherry": (50, "II"),
    "Pune": (39, "III"), "Raipur": (39, "II"), "Rajkot": (39, "III"), "Ranchi": (39, "II"), "Roorkee": (39, "IV"),
    "Rourkela": (39, "II"), "Shimla": (39, "IV"), "Srinagar": (39, "V"), "Surat": (44, "III"),
    "Tiruchirappalli": (47, "II"), "Thiruvananthapuram": (39, "III"), "Udaipur": (47, "II"), "Vadodara": (44, "III"),
    "Varanasi": (47, "III"), "Vijayawada": (50, "III"), "Visakhapatnam": (50, "II"),
}
# the project site is not in either list: values as adopted in the project calculation
PROJECT_SITES = {"Dahej / Bharuch (project site)": (44, "III", "as adopted in CAL-003 (Vb 44 m/s, zone III) from the code maps")}

# IS 875-3:2015 Table 1, k1 for a 100-year design life (50-year life: k1 = 1.0)
K1_100 = [(33, 1.05), (39, 1.06), (44, 1.07), (47, 1.07), (50, 1.08), (55, 1.08)]
# IS 875-3:2015 Table 2, k2 by height (m) for terrain categories 1-4
K2 = {10: (1.05, 1.00, 0.91, 0.80), 15: (1.09, 1.05, 0.97, 0.80), 20: (1.12, 1.07, 1.01, 0.80),
      30: (1.15, 1.12, 1.06, 0.97), 50: (1.20, 1.17, 1.12, 1.10)}
# IS 875-3:2015 cl. 6.3.4: k4 in the ~60 km cyclonic coastal belt (east coast and Gujarat)
K4_INDUSTRIAL = 1.15
# API 650 Table E-1 site coefficients (ASCE 7): Fa by Ss and Fv by S1
FA = {"B": (1.0, 1.0, 1.0, 1.0, 1.0), "C": (1.2, 1.2, 1.1, 1.0, 1.0), "D": (1.6, 1.4, 1.2, 1.1, 1.0),
      "E": (2.5, 1.7, 1.2, 0.9, 0.9)}
FA_SS = (0.25, 0.5, 0.75, 1.0, 1.25)
FV = {"B": (1.0, 1.0, 1.0, 1.0, 1.0), "C": (1.7, 1.6, 1.5, 1.4, 1.3), "D": (2.4, 2.0, 1.8, 1.6, 1.5),
      "E": (3.5, 3.2, 2.8, 2.4, 2.4)}
FV_S1 = (0.1, 0.2, 0.3, 0.4, 0.5)
# IS 1893-1:2016 spectrum, Sa/g at T = 1 s
SA_1S = {"I (rock / hard soil)": 1.00, "II (medium soil)": 1.36, "III (soft soil)": 1.67}
# API 650 Table E-4 response modification
RW = {"mechanically anchored": (4.0, 2.0), "self-anchored": (3.5, 2.0)}
K_DAMP = 1.5   # API 650 E.2.2: 5% to 0.5% damping


def _interp(x: float, xs, ys) -> float:
    if x <= xs[0]:
        return ys[0]
    for (x0, y0), (x1, y1) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return ys[-1]


def options() -> dict:
    return {"cities": sorted(CITIES) + list(PROJECT_SITES) + ["Other (enter Vb and zone)"],
            "zones": list(ZONE_Z), "design_life": ["50 years", "100 years"], "terrain": [1, 2, 3, 4],
            "site_class": list(FA), "soil_type": list(SA_1S), "anchorage": list(RW)}


def site_defaults(p: dict, D: Optional[float], HL: Optional[float], H: Optional[float]) -> dict:
    """p: city, [Vb, zone if Other], design_life, terrain, coastal_belt (bool), site_class, soil_type,
    importance I, anchorage, Q, TL. Returns values {key: (value, source)} and the working."""
    city = p.get("city") or ""
    if city in CITIES:
        Vb, zone = CITIES[city]
        src_vb, src_z = f"{SOURCE_VB}: {city}", f"{SOURCE_Z}: {city} zone {zone}"
    elif city in PROJECT_SITES:
        Vb, zone, note = PROJECT_SITES[city]
        src_vb = src_z = f"{city}: {note}"
    else:
        Vb, zone = float(p["Vb"]), str(p["zone"])
        src_vb, src_z = f"Entered for {city or 'site'} (IS 875-3 Fig. 1)", f"Entered zone {zone} (IS 1893-1 Fig. 1)"
    Vb = float(Vb)
    Z = ZONE_Z[zone]
    vals: dict[str, tuple[float, str]] = {"Vb": (Vb, src_vb)}
    work = [f"Vb = {Vb:g} m/s ({src_vb})", f"Zone {zone}: Z = {Z:g} (IS 1893-1 Table 3)"]
    # wind factors
    if p.get("design_life") == "100 years":
        k1 = _interp(Vb, [v for v, _ in K1_100], [k for _, k in K1_100])
        vals["k1"] = (round(k1, 3), "IS 875-3:2015 Table 1, 100-year design life")
    else:
        vals["k1"] = (1.0, "IS 875-3:2015 Table 1, 50-year design life")
    tc = int(p.get("terrain") or 2)
    if H:
        hs = sorted(K2)
        k2 = _interp(min(max(H, 10.0), 50.0), hs, [K2[h][tc - 1] for h in hs])
        vals["k2"] = (round(k2, 3), f"IS 875-3:2015 Table 2, terrain category {tc}, height {H:g} m")
    vals["k3"] = (1.0, "IS 875-3:2015 cl. 6.3.3, flat terrain (change for hills or cliffs)")
    if p.get("coastal_belt"):
        vals["k4"] = (K4_INDUSTRIAL, "IS 875-3:2015 cl. 6.3.4, industrial structure in the cyclonic coastal belt")
    else:
        vals["k4"] = (1.0, "IS 875-3:2015 cl. 6.3.4, outside the cyclonic coastal belt")
    # seismic
    sc, st = p.get("site_class") or "D", p.get("soil_type") or "II (medium soil)"
    I = float(p.get("importance") or 1.5)
    Q = float(p.get("Q") or 1.0)
    TL = float(p.get("TL") or 4.0)
    rwi, rwc = RW[p.get("anchorage") or "mechanically anchored"]
    So, Ss, S1 = Z, 2.5 * Z, Z * SA_1S[st]
    Fa, Fv = _interp(Ss, FA_SS, FA[sc]), _interp(S1, FV_S1, FV[sc])
    SDS, SD1 = Q * Fa * Ss, Q * Fv * S1
    Ai = max(SDS * I / rwi, 0.007)
    work += [f"So = Z = {So:g}; Ss = 2.5 Z = {Ss:.3f}; S1 = Z x Sa/g(1 s) = {Z:g} x {SA_1S[st]} = {S1:.3f}",
             f"Site class {sc}: Fa = {Fa:.3f}, Fv = {Fv:.3f} (API 650 Table E-1)",
             f"SDS = Q Fa Ss = {SDS:.3f}; SD1 = Q Fv S1 = {SD1:.3f}",
             f"Ai = SDS I / Rwi = {SDS:.3f} x {I:g} / {rwi:g} = {Ai:.4f}"]
    vals["Ai"] = (round(Ai, 4), f"API 650 E.4.6.1 with IS 1893 zone {zone} (Z {Z:g}), site class {sc}, I {I:g}, Rwi {rwi:g}")
    if D and HL:
        Ks = 0.578 / math.sqrt(math.tanh(3.68 * HL / D))
        Tc = 1.8 * Ks * math.sqrt(D)
        if Tc <= TL:
            Ac = K_DAMP * SD1 / Tc * I / rwc
            form = "K SD1 (1/Tc) I / Rwc"
        else:
            Ac = K_DAMP * SD1 * TL / Tc ** 2 * I / rwc
            form = "K SD1 (TL / Tc^2) I / Rwc"
        Ac = min(Ac, Ai)
        work += [f"Tc = 1.8 Ks sqrt(D) = {Tc:.2f} s (Ks {Ks:.3f}); TL = {TL:g} s",
                 f"Ac = {form} = {Ac:.4f} (not more than Ai)"]
        vals["Ac"] = (round(Ac, 4), f"API 650 E.4.6.1 with IS 1893 zone {zone}, Tc {Tc:.2f} s, TL {TL:g} s, K {K_DAMP}, Rwc {rwc:g}")
    else:
        work.append("Ac needs the tank diameter and liquid height: enter them first")
    return {"city": city, "zone": zone, "Z": Z, "values": {k: {"value": v, "source": s} for k, (v, s) in vals.items()},
            "working": work}
