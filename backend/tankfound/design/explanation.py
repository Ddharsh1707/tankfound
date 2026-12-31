"""An engineer's written explanation for a failing check.

The app accepts an explanation only when it gives a basis and a value that the check depends on (a soil stiffness
from the soil report, a design water table, a vendor-confirmed load, a plate-load-test SBC, bars provided, or a method
the code allows). It then sets that input, records the explanation as the input's source, and the whole design is
re-checked: the status comes from the checks, never from the explanation.

An explanation with no value or basis ("verified by engineers", "manual calculation passed") cannot change a code
check: the reply says so, says what physically happens if the design is built as it is, and lists what would count.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Optional

from .run import DesignInput, FieldValue, TableValue, run_checks, with_derived

CAUSE_IDS = {"Tank pad bearing": ("BRG-PAD-OPERATING", "BRG-PAD-HYDROTEST", "BRG-RW-TOTAL"),
             "Ringwall footing pressure": ("BRG-RW-DL", "BRG-RW-EL", "BRG-RW-WL"),
             "Settlement": ("SET-CENTRE", "SET-EDGE", "SET-DIFF", "SET-IMM-EDGE", "SET-IMM-DIFF"),
             "Wind sliding and overturning": ("WIND-SLIDE", "WIND-OT"),
             "Global uplift": ("UPL-CBR", "UPL-PRESS", "UPL-TOTAL", "UPL-WIND")}

_NUM = r"(\d+(?:[.,]\d+)?)"

# What happens if the design is built as it is, for each cause (titles match calcsheet.why_fail)
CONSEQUENCE = {
    "Tank pad bearing": "The ground under the full tank is loaded beyond its safe capacity. During hydrotest the soil "
                        "can yield under the tank: sudden, uneven settlement, the tank tilts, the bottom plate buckles "
                        "and the ringwall cracks. Repair means emptying, jacking and re-levelling the tank.",
    "Ringwall footing pressure": "In the design earthquake (or wind) the soil under one side of the ringwall footing is "
                                 "loaded beyond its allowable pressure. That side settles more, the ringwall tilts and "
                                 "the shell-to-bottom joint is strained; the tank may need re-levelling afterwards.",
    "Settlement": "The tank settles more than the limits allow. The shell tilts out of plumb, nozzles and pipe "
                  "connections are strained, and the shell-to-bottom joint is overstressed. Repair means jacking and "
                  "re-levelling.",
    "Wind sliding and overturning": "In the design wind with the tank empty, the tank and its foundation are not heavy "
                                    "enough to resist with the required margin: they can shift or rock on the soil, "
                                    "straining the pipe connections.",
    "Global uplift": "If the water table rises to the design level while the full design uplift acts, the foundation "
                     "is not heavy enough and the ringwall can lift at the bolts on the uplift side.",
}

# The explanations each cause can accept: (kind, label, how to write it)
ACCEPTS = {
    "Tank pad bearing": [("sbc", "Improved net SBC proven by plate load tests",
                          "plate load test after improvement gives SBC 200 kPa (or 20 t/m2)")],
    "Ringwall footing pressure": [
        ("seis_inc", "Seismic bearing increase allowed by the soil report (IS 1893 Table 1)",
         "soil report allows 50% increase in bearing for seismic"),
        ("wind_inc", "Wind bearing increase allowed by the soil report", "soil report allows 25% increase for wind"),
        ("sbc", "Improved net SBC proven by plate load tests", "plate load test gives SBC 180 kPa")],
    "Settlement": [("es", "Soil stiffness from the soil report", "soil report gives Es = 60 MPa"),
                   ("cc", "Compression index and void ratio from the soil report", "soil report gives Cc 0.08, e0 0.7"),
                   ("limits", "Settlement limits from the tender or specification",
                    "tender allows 185 mm at the centre, 110 mm at the edge, 75 mm differential")],
    "Wind sliding and overturning": [("wind", "Wind shear confirmed by the vendor", "vendor confirms wind shear 721 kN"),
                                     ("mu", "Base friction from the specification", "friction coefficient 0.5")],
    "Global uplift": [("gwt", "Design water table from the soil report", "design water table 3 m below ground"),
                      ("uplift", "Design uplift confirmed by the vendor", "vendor uplift 6000 kN")],
}

# Phrases that are an approval, not a basis
_APPROVAL = ("verified", "approved", "checked by", "proven", "manual", "safe", "correct", "signed", "engineer said",
             "passed", "ok as per", "accepted by")


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _near(text: str, words: tuple[str, ...], unit_re: str, window: int = 60) -> Optional[tuple[float, str]]:
    """A number with a unit within `window` characters after one of `words`."""
    for w in words:
        for m in re.finditer(re.escape(w), text):
            seg = text[m.end(): m.end() + window]
            n = re.search(_NUM + r"\s*(" + unit_re + r")(?![a-z])", seg)
            if n:
                return _num(n.group(1)), n.group(2)
    return None


def _cracked(t: str) -> bool:
    return any(p in t for p in ("water-tight", "watertight", "water tight", "not liquid", "no liquid",
                                "not water retaining", "not a liquid", "retains soil", "holds soil", "soil only",
                                "cracked basis", "cracked section", "is 3370 not", "is 3370 does not",
                                "not required to be water"))


def interpret(inp: DesignInput, cause: str, text: str) -> dict[str, Any]:
    """Read an explanation for one cause. Returns what was understood and the input changes it supports."""
    t = " " + re.sub(r"\s+", " ", (text or "").lower()) + " "
    changes: list[dict[str, Any]] = []
    table: Optional[list[dict]] = None
    notes: list[str] = []

    def val(k):
        f = inp.values.get(k)
        return None if f is None else f.value

    def change(key, label, to, unit, lo, hi):
        if not (lo <= to <= hi):
            notes.append(f"{label} {to:g} {unit} is outside the range the app accepts ({lo:g} to {hi:g} {unit}).")
            return
        changes.append({"key": key, "label": label, "from": val(key), "to": to, "unit": unit})

    kinds = {k for k, _, _ in ACCEPTS.get(cause, [])}
    if "sbc" in kinds:
        r = _near(t, ("plate load", "sbc", "bearing capacity", "safe bearing", "improved"), r"kpa|kn/m2|kn/m²|t/m2|t/m²")
        if r:
            v = r[0] * (9.81 if r[1].startswith("t/") else 1.0)
            change("sbc_net", "Net allowable SBC (design)", round(v, 1), "kPa", 30, 1500)
    if "bars" in kinds:
        m = re.search(r"\b[tty#]?\s?(8|10|12|16|20|25|32)\s*(?:mm)?\s*@\s*(\d{2,3})", t)
        if m:
            change("dist_bar_dia", "Footing circumferential bar diameter", float(m.group(1)), "mm", 8, 40)
            change("dist_spacing", "Footing circumferential bar spacing", float(m.group(2)), "mm", 50, 300)
    if "es" in kinds:
        r = _near(t, (" es ", "es=", "es =", "modulus", "stiffness", "young", "elastic"), r"mpa|kpa|kn/m2|kn/m²")
        if r:
            es = r[0] * (1000.0 if r[1] == "mpa" else 1.0)
            if 1000 <= es <= 1e6:
                change("Es", "Soil stiffness Es", es, "kPa", 1000, 1e6)
        if r and inp.soil_layers and inp.soil_layers.rows:
            es = r[0] * (1000.0 if r[1] == "mpa" else 1.0)
            if 1000 <= es <= 1e6:
                rows = [dict(x) for x in inp.soil_layers.rows]
                old = ", ".join(f"{float(x.get('Es') or 0) / 1000:g}" for x in rows)
                for x in rows:
                    x["Es"] = es
                table = rows
                changes.append({"key": "soil_layers.Es", "label": "Soil stiffness Es, every layer of the soil table",
                                "from": old, "to": es / 1000.0, "unit": "MPa"})
                if len(rows) > 1:
                    notes.append("One Es was given, so it is applied to every soil layer; enter layer-by-layer values "
                                 "in the soil table if the report gives them.")
            else:
                notes.append("Es must be between 1 and 1000 MPa.")
    if "cc" in kinds:
        m = re.search(r"\bcc\b[^0-9]{0,15}(0[.,]\d+)", t)
        if m:
            change("cc_layer", "Compression index Cc", _num(m.group(1)), "-", 0.001, 2.0)
        m = re.search(r"\be0\b[^0-9]{0,15}(\d[.,]\d+)", t) or re.search(r"void ratio[^0-9]{0,15}(\d[.,]\d+)", t)
        if m:
            change("e0_layer", "Initial void ratio e0", _num(m.group(1)), "-", 0.1, 5.0)
    for kind, key, words, label in (("seis_inc", "seismic_bearing_increase", ("seismic", "earthquake"),
                                     "Bearing capacity increase, seismic"),
                                    ("wind_inc", "wind_bearing_increase", ("wind",), "Bearing capacity increase, wind")):
        if kind not in kinds:
            continue
        for w in words:
            m = re.search(r"(\d{1,2})\s*%[^.]{0,60}" + w, t) or re.search(w + r"[^.]{0,60}?(\d{1,2})\s*%", t)
            if m:
                change(key, label, round(1 + float(m.group(1)) / 100.0, 3), "-", 1.0, 1.5)
                break
    if "limits" in kinds:
        for key, words, label in (("limit_centre", ("centre", "center"), "Settlement limit, centre"),
                                  ("limit_edge", ("edge", "periphery"), "Settlement limit, edge"),
                                  ("limit_diff", ("differential", "difference"), "Settlement limit, differential")):
            r = _near(t, words, r"mm", 40)
            if r and any(w in t for w in ("limit", "allow", "permissible", "tender", "spec")):
                change(key, label, r[0], "mm", 5, 1000)
    if "wind" in kinds:
        r = _near(t, ("wind shear", "wind force", "wind load", "base shear", "wind"), r"kn")
        if r:
            change("wind_shear", "Wind base shear", r[0], "kN", 1, 1e6)
    if "mu" in kinds:
        m = re.search(r"(?:friction|mu|μ)[^0-9]{0,25}(0[.,]\d+)", t)
        if m:
            change("mu", "Base friction coefficient", _num(m.group(1)), "-", 0.2, 0.6)
    if "gwt" in kinds:
        r = _near(t, ("water table", "gwt", "ground water", "groundwater"), r"m")
        if r:
            change("gwt_depth", "Design groundwater depth below FGL", r[0], "m", 0, 100)
    if "uplift" in kinds:
        r = _near(t, ("uplift",), r"kn")
        if r:
            if "vendor" in t:
                change("uplift_vendor", "Total uplift force as per vendor report", r[0], "kN", 0, 1e6)
            else:
                change("uplift_mds", "Design uplift (MDS / tender)", r[0], "kN", 0, 1e6)

    accepted = bool(changes)
    forms = [f"{label}, e.g. \u201c{ex}\u201d" for _, label, ex in ACCEPTS.get(cause, [])]
    approval = any(w in t for w in _APPROVAL)
    if accepted:
        reply = ("Accepted. The app will use " + "; ".join(
            f"{c['label']} = {c['to']:g} {c['unit']}".strip() if isinstance(c["to"], (int, float))
            else f"{c['label']} = {c['to']}" for c in changes)
                 + ", record your explanation as the source, and re-check the whole design. The new result comes "
                   "from the checks, so it may still fail if the value is not enough.")
    else:
        reply = ("This explanation cannot change the result: the app re-checks with the code formulas, and "
                 + ("an approval or a manual result does not change the load, the soil or the formula. "
                    if approval else "it gives no value or basis that this check depends on. ")
                 + "To be used, the explanation must state one of: " + "; ".join(forms) + ".")
    return {"cause": cause, "accepted": accepted, "changes": changes, "table": table, "notes": notes,
            "reply": reply, "consequence": "" if accepted else CONSEQUENCE.get(cause, ""), "forms": forms}


def apply(inp: DesignInput, cause: str, text: str) -> dict[str, Any]:
    """Interpret, and when accepted return the design with the changes made and the explanation recorded."""
    r = interpret(inp, cause, text)
    if not r["accepted"]:
        return {**r, "input": None}
    d = inp.model_copy(deep=True)
    when = dt.date.today().isoformat()
    src = f"Engineer's explanation ({when}): \u201c{text.strip()[:300]}\u201d"
    for c in r["changes"]:
        if c["key"] == "soil_layers.Es":
            d.soil_layers = TableValue(rows=r["table"], verified=False, source=src)
        else:
            d.values[c["key"]] = FieldValue(value=c["to"], verified=False, source=src)
    res = {c.check_id: c for c in run_checks(with_derived(d))}
    after = [{"id": i, "name": res[i].name, "status": res[i].status.value, "demand": res[i].demand,
              "capacity": res[i].capacity, "unit": res[i].unit} for i in CAUSE_IDS.get(cause, ()) if i in res]
    still = [x for x in after if x["status"] == "FAIL"]
    if still:
        r["reply"] += (" With this value it still fails: " + "; ".join(
            f"{x['name']} {x['demand']:.4g} against {x['capacity']:.4g} {x['unit']}" for x in still) + ".")
        r["consequence"] = CONSEQUENCE.get(cause, "")
    elif after:
        r["reply"] += " With this value these checks pass."
    d.meta.explanations = [*d.meta.explanations,
                           {"cause": cause, "text": text.strip()[:1000], "date": when,
                            "changes": [{k: c[k] for k in ("label", "from", "to", "unit")} for c in r["changes"]]}]
    return {**r, "after": after, "input": d.model_dump()}
