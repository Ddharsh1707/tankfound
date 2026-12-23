"""Read the essential answers from an uploaded document, without any AI service.

Works on Excel workbooks (.xlsx), CSV / text files and PDFs that contain text (not scanned images). Each value found
comes back with where it was found (sheet and cell, or page and line) and the text around it, so the user accepts or
rejects it. Only plain unit changes are made (kN to t, t/m2 to kPa, MPa to kPa, mm to m), and each one is stated.
Nothing is calculated or guessed."""
from __future__ import annotations

import base64
import csv
import io
import re
from typing import Any, Optional

G = 9.80665
NUM = r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-+]?\d+(?:\.\d+)?"

# key -> (label patterns in priority order, exclusions, kind)
RULES: dict[str, tuple[list[str], list[str], str]] = {
    "D": ([r"inner diameter of (?:the )?tank", r"tank (?:inside |inner |nominal )?diameter", r"nominal diameter",
           r"diameter of (?:the )?tank", r"\btank dia\b", r"shell diameter"],
          [r"bolt", r"anchor", r"top plate", r"crown", r"pile", r"bar", r"outer", r"ring ?wall", r"foundation"], "length"),
    "H": ([r"height of (?:the )?tank\b", r"shell height", r"tank height", r"height of (?:the )?shell"],
          [r"liquid", r"cone", r"roof", r"ring ?wall", r"above"], "length"),
    "HL": ([r"height of (?:the )?stored liquid", r"(?:max(?:imum)?|design) liquid (?:height|level)", r"liquid height",
            r"depth of liquid", r"\bhll\b", r"\bmax\.? fill"], [r"hydro ?test", r"water"], "length"),
    "rho": ([r"density of (?:the )?stored liquid", r"(?:product|liquid|fluid) density", r"\bdensity\b"],
            [r"water", r"steel", r"concrete", r"soil", r"bulk", r"dry"], "density"),
    "sg": ([r"specific gravity"], [r"soil", r"solids"], "plain"),
    "pressure": ([r"design (?:internal )?pressure", r"internal pressure", r"operating pressure"],
                 [r"vacuum", r"external", r"hydro ?dynamic", r"wind", r"test"], "pressure"),
    "uplift": ([r"uplift (?:force )?as per tender", r"tender uplift", r"design uplift", r"uplift (?:force|load)", r"\buplift\b"],
               [r"moment", r"seismic", r"wind", r"pressure", r"factor", r"buoyan", r"\bnet\b"], "force"),
    "empty_t": ([r"empty weight", r"erection weight", r"dead weight of (?:the )?tank", r"weight of (?:the )?empty tank"],
                [], "weight"),
    "operating_t": ([r"operating weight", r"weight in operation", r"operating load"], [], "weight"),
    "hydrotest_t": ([r"hydro ?test weight", r"test weight", r"weight full of water"], [], "weight"),
    "sbc": ([r"net safe bearing capacity", r"safe bearing capacity", r"allowable bearing (?:capacity|pressure)",
             r"\bsbc\b", r"bearing capacity"], [r"ultimate", r"gross", r"pile", r"increase", r"factor", r"improv"], "stress"),
    "es": ([r"modulus of elasticity of (?:the )?soil", r"soil modulus", r"elastic modulus of soil",
            r"young'?s modulus of soil", r"\bes\b\s*="], [r"steel", r"concrete", r"tank"], "modulus"),
    "gwt": ([r"ground ?water (?:table|level)", r"water table", r"\bgwt\b"], [], "depth"),
    "Df": ([r"depth of foundation", r"founding depth", r"foundation depth", r"founding level below"], [], "length"),
    "pad": ([r"ring ?wall above ground", r"top of (?:tank )?pad above", r"pad height", r"plinth height"], [], "length"),
    "vb": ([r"basic wind speed", r"\bvb\b"], [], "speed"),
    "zone": ([r"seismic zone", r"earthquake zone", r"zone factor"], [], "zone"),
    "pile_dia": ([r"pile diameter", r"diameter of pile"], [], "length"),
    "pile_length": ([r"pile length", r"length of pile"], [], "length"),
    "pile_comp": ([r"(?:safe )?(?:vertical |compression )(?:load )?capacity", r"safe compression"], [r"tension", r"uplift", r"lateral"], "force"),
    "pile_tension": ([r"(?:safe )?(?:tension|uplift|pull[- ]?out) capacity", r"safe tension"], [], "force"),
    "pile_lateral": ([r"(?:safe )?(?:lateral|horizontal) (?:load )?capacity", r"safe lateral"], [], "force"),
}
LABELS = {"D": "Tank diameter", "H": "Shell height", "HL": "Liquid height", "rho": "Product density",
          "pressure": "Internal pressure", "uplift": "Design uplift", "empty_t": "Empty weight",
          "operating_t": "Operating weight", "hydrotest_t": "Hydrotest weight", "sbc": "Net safe bearing capacity",
          "es": "Soil modulus Es", "gwt": "Groundwater depth", "Df": "Founding depth", "pad": "Top of pad above ground",
          "vb": "Basic wind speed", "zone": "Seismic zone", "pile_dia": "Pile diameter", "pile_length": "Pile length",
          "pile_comp": "Safe compression per pile", "pile_tension": "Safe tension per pile",
          "pile_lateral": "Safe lateral load per pile"}
RANGE = {"D": (2, 150), "H": (2, 40), "HL": (1, 40), "rho": (400, 2500), "sg": (0.4, 2.5), "pressure": (0, 100),
         "uplift": (1, 1e6), "empty_t": (1, 1e5), "operating_t": (1, 1e6), "hydrotest_t": (1, 1e6), "sbc": (20, 3000),
         "es": (1000, 1e7), "gwt": (0, 60), "Df": (0, 10), "pad": (0, 5), "vb": (30, 60), "pile_dia": (0.2, 3),
         "pile_length": (3, 80), "pile_comp": (50, 50000), "pile_tension": (10, 50000), "pile_lateral": (5, 5000)}
UNITS = {"D": "m", "H": "m", "HL": "m", "rho": "kg/m3", "pressure": "kPa", "uplift": "kN", "empty_t": "t",
         "operating_t": "t", "hydrotest_t": "t", "sbc": "kPa", "es": "kPa", "gwt": "m", "Df": "m", "pad": "m",
         "vb": "m/s", "zone": "", "pile_dia": "m", "pile_length": "m", "pile_comp": "kN", "pile_tension": "kN",
         "pile_lateral": "kN"}


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _unit_after(text: str) -> str:
    m = re.match(r"\s*\|?\s*([A-Za-z/%°\.0-9³²]+(?:\s*/\s*[A-Za-z0-9³²]+)?)", text)
    return (m.group(1) if m else "").strip().lower().replace("³", "3").replace("²", "2")


def _convert(kind: str, v: float, unit: str) -> tuple[Optional[float], str]:
    """Plain unit changes only. Returns (value in the answer's unit, note) or (None, reason)."""
    u = unit.replace(" ", "")
    if kind in ("length", "depth"):
        if u.startswith("mm"):
            return v / 1000, "mm to m"
        if u.startswith("cm"):
            return v / 100, "cm to m"
        if u in ("", "m", "m.", "mtr", "metre", "meter", "meters", "metres") or u.startswith("m"):
            return v, ""
        return None, f"unit '{unit}'"
    if kind == "weight":
        if u.startswith("kn"):
            return v / G, "kN to t (÷ 9.807)"
        if u.startswith("mn"):
            return v * 1000 / G, "MN to t"
        if "/" in u:
            return None, f"unit '{unit}'"
        if u in ("t", "ton", "tons", "tonne", "tonnes", "mt") or u.startswith("ton"):
            return v, ""
        if u.startswith("kg"):
            return v / 1000, "kg to t"
        return None, f"unit '{unit}'"
    if kind == "force":
        if "/" in u:
            return None, f"unit '{unit}'"
        if u.startswith("kn"):
            return v, ""
        if u in ("t", "ton", "tons", "tonne", "tonnes", "mt"):
            return v * G, "t to kN (x 9.807)"
        if u.startswith("mn"):
            return v * 1000, "MN to kN"
        return None, f"unit '{unit}'"
    if kind in ("stress", "pressure", "modulus"):
        if u.startswith(("kn/m2", "kpa", "kn/sqm", "kn/m^2")):
            return v, ""
        if u.startswith(("t/m2", "t/sqm", "t/m^2")):
            return v * G, "t/m2 to kPa (x 9.807)"
        if u.startswith(("mpa", "n/mm2")):
            return v * 1000, "MPa to kPa"
        if u.startswith(("kg/cm2", "kgf/cm2")):
            return v * G * 10, "kg/cm2 to kPa (x 98.07)"
        if u.startswith("mbar"):
            return v / 10, "mbar to kPa"
        if u.startswith(("mmwc", "mmh2o")):
            return v * G / 1000, "mm water to kPa"
        if u.startswith("pa"):
            return v / 1000, "Pa to kPa"
        if kind == "modulus" and u.startswith("kn/m2"):
            return v, ""
        return None, f"unit '{unit}'"
    if kind == "density":
        if u.startswith(("kg/m3", "kg/cum", "kg/m^3")):
            return v, ""
        if u.startswith(("kn/m3", "kn/cum")):
            return v * 1000 / G, "kN/m3 to kg/m3"
        if u.startswith(("t/m3", "g/cm3", "g/cc")):
            return v * 1000, "t/m3 to kg/m3"
        return None, f"unit '{unit}'"
    if kind == "speed":
        if u.startswith(("m/s", "m/sec", "mps")) or u == "":
            return v, ""
        if u.startswith(("km/h", "kmph", "kmh")):
            return v / 3.6, "km/h to m/s"
        return None, f"unit '{unit}'"
    return v, ""


ROMAN = {"2": "II", "3": "III", "4": "IV", "5": "V", "ii": "II", "iii": "III", "iv": "IV", "v": "V"}
ZFAC = {"0.10": "II", "0.1": "II", "0.16": "III", "0.24": "IV", "0.36": "V"}


def _lines(name: str, data: bytes) -> list[tuple[str, str]]:
    """(where, text) for every row / line of the document."""
    low = name.lower()
    out: list[tuple[str, str]] = []
    if low.endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                cells = [c for c in row if c.value not in (None, "")]
                if cells:
                    out.append((f"{ws.title}!{cells[0].coordinate}",
                                " | ".join(f"{c.value}" for c in cells)))
        return out
    if low.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        for i, p in enumerate(reader.pages[:200]):
            for j, line in enumerate((p.extract_text() or "").splitlines()):
                if line.strip():
                    out.append((f"page {i + 1}, line {j + 1}", line))
        return out
    text = data.decode("utf-8", errors="replace")
    if low.endswith(".csv"):
        for i, row in enumerate(csv.reader(io.StringIO(text))):
            if any(c.strip() for c in row):
                out.append((f"row {i + 1}", " | ".join(c for c in row if c.strip())))
        return out
    return [(f"line {i + 1}", l) for i, l in enumerate(text.splitlines()) if l.strip()]


def _find(key: str, lines: list[tuple[str, str]]) -> list[dict[str, Any]]:
    pats, excl, kind = RULES[key]
    found = []
    for pri, pat in enumerate(pats):
        for where, text in lines:
            lt = text.lower()
            m = re.search(pat, lt)
            if not m or any(re.search(x, lt) for x in excl):
                continue
            rest = text[m.end():]
            if kind == "zone":
                z = re.search(r"\b(ii|iii|iv|v|2|3|4|5)\b", rest.lower())
                f = re.search(r"\b(0\.10|0\.1|0\.16|0\.24|0\.36)\b", rest)
                val = ROMAN.get(z.group(1)) if z and "factor" not in pat else (ZFAC.get(f.group(1)) if f else None)
                if val:
                    found.append({"key": key, "value": val, "where": where, "text": text.strip()[:160], "note": "",
                                  "priority": pri})
                continue
            nm = re.search(NUM, rest)
            if not nm or nm.start() > 45 or re.search(r"[*+/^]|\(\s*[-+]?\d|\d", rest[:nm.start()]):
                continue                     # number must follow the label directly, not sit inside a formula
            v = _num(nm.group(0))
            unit = _unit_after(rest[nm.end():])
            if kind == "plain":
                conv, note = v, ""
            else:
                conv, note = _convert(kind, v, unit)
            lo, hi = RANGE.get(key, (-1e18, 1e18))
            if conv is None or not lo <= conv <= hi:
                continue
            found.append({"key": key, "value": round(conv, 4), "raw": f"{nm.group(0)} {unit}".strip(), "where": where,
                          "text": text.strip()[:160], "note": note, "priority": pri})
        if found:
            break
    return found


def read_document(name: str, data: bytes) -> dict[str, Any]:
    try:
        lines = _lines(name, data)
    except Exception as e:                                         # unreadable file: say so, never guess
        return {"ok": False, "message": f"Could not read {name}: {e}", "found": []}
    if not lines:
        return {"ok": False, "message": f"No text in {name}. A scanned PDF has no text: type the values instead.",
                "found": []}
    found: list[dict[str, Any]] = []
    for key in RULES:
        hits = _find(key, lines)
        if not hits:
            continue
        best = hits[0]
        others = sorted({h["value"] for h in hits[1:] if h["value"] != best["value"]}, key=str)[:3]
        found.append({**best, "label": LABELS.get(key, key), "unit": UNITS.get(key, ""), "others": others})
    by = {f["key"]: f for f in found}
    if "rho" not in by and "sg" in by:                              # specific gravity -> density
        sg = by.pop("sg")
        found = [f for f in found if f["key"] != "sg"]
        found.append({**sg, "key": "rho", "label": "Product density", "unit": "kg/m3",
                      "value": round(sg["value"] * 1000, 1), "note": "specific gravity x 1000"})
    else:
        found = [f for f in found if f["key"] != "sg"]
    return {"ok": True, "name": name, "lines": len(lines), "found": found}


def read_document_b64(name: str, b64: str) -> dict[str, Any]:
    return read_document(name, base64.b64decode(b64))
