"""Phase 9 - PDF engineering calculation report.

The report is a rendering of the engine's own results (run_design output,
geometry, optimisation record), so it cannot disagree with the calculation.
Every number shown comes from a CalcStep or CheckResult.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import math
from typing import Any, Optional

from reportlab.graphics.shapes import Circle, Drawing, Group, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from .. import __version__
from ..core import clauses as C
from ..design.geometry import geometry
from ..design.run import DesignInput, run_design, with_derived
from ..design.schema import FIELDS, GROUPS, METHODS, TABLES
from . import drawings as DW

INK = colors.HexColor("#14181f")
STEEL = colors.HexColor("#3b4656")
LINE = colors.HexColor("#c9d0d8")
ACCENT = colors.HexColor("#1d4e89")
STATUS_COL = {"PASS": colors.HexColor("#1f7a4d"), "FAIL": colors.HexColor("#b42318"),
              "NOT_CHECKED": colors.HexColor("#667085")}
STATUS_BG = {"PASS": colors.HexColor("#e3f3ea"), "FAIL": colors.HexColor("#fdecea"),
             "NOT_CHECKED": colors.HexColor("#eef0f3")}

ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=13, textColor=INK,
                    spaceBefore=10, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=10.5, textColor=INK,
                    spaceBefore=8, spaceAfter=4)
BODY = ParagraphStyle("B", parent=ss["BodyText"], fontName="Helvetica", fontSize=9, leading=12, textColor=INK,
                      alignment=TA_LEFT)
SMALL = ParagraphStyle("S", parent=BODY, fontSize=7.6, leading=9.6, textColor=STEEL)
CELL = ParagraphStyle("C", parent=BODY, fontSize=7.6, leading=9.4)
MONO = ParagraphStyle("M", parent=CELL, fontName="Courier", fontSize=7.2, leading=9)
NOTE = ParagraphStyle("N", parent=BODY, fontSize=8.4, leading=11, textColor=STEEL)


def esc(x: Any) -> str:
    return (str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def fmt(x: Optional[float], unit: str = "") -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "–"
    a = abs(x)
    s = f"{x:,.0f}" if a >= 1000 else f"{x:.1f}" if a >= 10 else f"{x:.2f}" if a >= 1 else f"{x:.3f}"
    return f"{s} {unit}".strip() if unit and unit != "-" else s


def _canonical(o: Any) -> Any:
    """Whole-number floats become ints, so 4.0 and 4 (as JavaScript sends it) fingerprint the same."""
    if isinstance(o, float) and math.isfinite(o) and o.is_integer():
        return int(o)
    if isinstance(o, dict):
        return {k: _canonical(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_canonical(v) for v in o]
    return o


def input_hash(inp: DesignInput) -> str:
    """SHA-256 of the canonical JSON of every input (sorted keys, whole-number floats as ints)."""
    return hashlib.sha256(json.dumps(_canonical(inp.model_dump()), sort_keys=True).encode()).hexdigest()


def tbl(rows: list[list], widths: list[float], header: bool = True, zebra: bool = True,
        extra: Optional[list] = None) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    st = [("FONT", (0, 0), (-1, -1), "Helvetica", 7.6), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LINEBELOW", (0, 0), (-1, -1), 0.25, LINE), ("TOPPADDING", (0, 0), (-1, -1), 2.2),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2), ("LEFTPADDING", (0, 0), (-1, -1), 3),
          ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    if header:
        st += [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.4), ("TEXTCOLOR", (0, 0), (-1, 0), STEEL),
               ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK)]
    if zebra:
        for i in range(1 if header else 0, len(rows)):
            if i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f6f7f8")))
    t.setStyle(TableStyle(st + (extra or [])))
    return t


def P(text: str, style: ParagraphStyle = CELL) -> Paragraph:
    return Paragraph(text, style)


METHOD_LIMITS = {
    "ringwall_strip": ["Ringwall strip treated as straight for bearing and footing design (D >> b).",
                       "Inner footing projection carries the liquid head and the pad fill up to the top of the ringwall."],
    "ringwall": ["The ringwall bears directly on the soil and is treated as a straight strip of width t for bearing."],
    "raft": ["Raft bearing by the rigid method (P/A + M/Z). Raft bending: axisymmetric plate on Winkler springs "
             "(finite elements) or a rigid free plate (closed form), operating and hydrotest only; the seismic "
             "overturning moment is not in the plate model and the edge zone needs a separate seismic bending check.",
             "Modulus of subgrade reaction ks is a geotechnical input; results are sensitive to it.",
             "Minimum steel 0.12% applied to each face (conservative)."],
    "piled_ringwall": ["Piles on the ringwall centreline, rigid ring: pile load = line load x pi D / n (+ overturning "
                       "share 4 M / (n D)). Pile capacities are geotechnical inputs.",
                       "The ringwall spans between piles as a closed ring of equal spans (support wL^2/12, span "
                       "wL^2/24); curvature torsion is neglected; deep-beam action to be confirmed where L/D < 2.5.",
                       "All base shear is assigned to the piles. The tank floor rests on the pad: pad bearing and "
                       "settlement of the soil inside the ring are still checked."],
    "piled_raft": ["Piles carry the full load (raft-soil contact ignored, conservative). Square pile grid inside "
                   "the raft edge distance; pile loads by rigid-cap statics.",
                   "Raft between piles designed as an interior flat-slab panel (IS 456 direct design method); "
                   "panels under the shell line load and at the raft edge need separate design.",
                   "Pile group settlement to be confirmed by the geotechnical engineer."],
    "other": ["Only tank-level checks (anchor steel, sliding) are automated; the foundation is engineer-defined."],
}


# ------------------------------------------------------------------ drawing
def section_drawing(g: dict, width: float = 170 * mm, height: float = 115 * mm) -> Optional[Drawing]:
    rings = {r["name"]: r for r in g.get("rings", [])}
    w = rings.get("ringwall") or rings.get("raft")
    if w is None:
        return None
    f = rings.get("footing") or w                   # widest member at the founding level
    pcc = rings.get("PCC")
    if "raft" in rings:
        R = (g.get("shell") or {}).get("r", w["r_out"] - 1.0)
        x0, x1 = R - 4.0, w["r_out"] + 1.6
    else:
        x0, x1 = f["r_in"] - 2.2, f["r_out"] + 1.6
    piles = g.get("piles") or {}
    pile_top = piles.get("y_top")
    y0 = min((pcc["y0"] if pcc else f["y0"]), (pile_top - 2.0) if pile_top is not None else 0.0) - 0.6
    y1 = w["y1"] + 1.4
    sc = min(width / (x1 - x0), height / (y1 - y0))
    X = lambda x: (x - x0) * sc
    Y = lambda y: (y - y0) * sc
    d = Drawing((x1 - x0) * sc, (y1 - y0) * sc)
    # ground
    d.add(Line(0, Y(0), X(x1), Y(0), strokeColor=colors.HexColor("#7a6a4f"), strokeWidth=0.8))
    d.add(String(X(x1) - 2, Y(0) + 2, "FGL +0.000", fontSize=6, fontName="Helvetica", textAnchor="end",
                 fillColor=STEEL))
    soil = rings.get("soil over outer projection")
    if soil:
        d.add(Rect(X(soil["r_in"]), Y(soil["y0"]), (soil["r_out"] - soil["r_in"]) * sc, (soil["y1"] - soil["y0"]) * sc,
                   fillColor=colors.HexColor("#eadfc8"), strokeColor=None))
    pad = g.get("pad")
    if pad:
        d.add(Rect(X(max(pad["r_in"], x0)), Y(pad["y0"]), (pad["r_out"] - max(pad["r_in"], x0)) * sc,
                   (pad["y1"] - pad["y0"]) * sc, fillColor=colors.HexColor("#eadfc8"), strokeColor=None))
        d.add(String(X(x0 + 0.1), Y(pad["y1"]) - 8, "tank pad fill", fontSize=6, fontName="Helvetica", fillColor=STEEL))
    if pile_top is not None:
        dp = piles["dia"]
        for x, z in piles.get("positions", []):
            if abs(z) < 1e-6 and x0 <= x <= x1:
                d.add(Rect(X(x - dp / 2), Y(pile_top - 2.0), dp * sc, 2.0 * sc,
                           fillColor=colors.HexColor("#c9cdd2"), strokeColor=INK, strokeWidth=0.5))
                d.add(String(X(x), Y(pile_top - 2.0) - 7, f"pile dia {dp:.2f} m", fontSize=5.6, fontName="Helvetica",
                             fillColor=STEEL, textAnchor="middle"))
    if pcc:
        xa = max(pcc["r_in"], x0)
        d.add(Rect(X(xa), Y(pcc["y0"]), (pcc["r_out"] - xa) * sc, (pcc["y1"] - pcc["y0"]) * sc,
                   fillColor=colors.HexColor("#9aa1aa"), strokeColor=INK, strokeWidth=0.4))
    for r in ({id(f): f, id(w): w}).values():
        xa = max(r["r_in"], x0)
        d.add(Rect(X(xa), Y(r["y0"]), (r["r_out"] - xa) * sc, (r["y1"] - r["y0"]) * sc,
                   fillColor=colors.HexColor("#c9cdd2"), strokeColor=INK, strokeWidth=0.7))
    rb = g.get("rebar") or {}
    for h in rb.get("hoops", []):
        d.add(Circle(X(h["r"]), Y(h["y"]), max(1.1, h["dia"] / 2 * sc), fillColor=colors.HexColor("#a5462b"),
                     strokeColor=None))
    an = g.get("anchors") or {}
    if an.get("n"):
        r = an["radius"]
        d.add(Line(X(r), Y(an["y_bottom"]), X(r), Y(an["y_top"]), strokeColor=INK, strokeWidth=1.6))
        d.add(Line(X(r) - 4, Y(an["y_bottom"]), X(r) + 4, Y(an["y_bottom"]), strokeColor=INK, strokeWidth=1.6))
    sh = g.get("shell")
    if sh:
        d.add(Line(X(sh["r"]), Y(w["y1"]), X(sh["r"]), Y(y1), strokeColor=ACCENT, strokeWidth=1.4))
        d.add(String(X(sh["r"]) + 3, Y(y1) - 8, "tank shell", fontSize=6, fontName="Helvetica", fillColor=ACCENT))
    for dim in g.get("dims", []):
        a, b = dim["a"], dim["b"]
        if not (x0 <= a[0] <= x1 and x0 <= b[0] <= x1 and y0 <= a[1] <= y1):
            continue
        d.add(Line(X(a[0]), Y(a[1]), X(b[0]), Y(b[1]), strokeColor=ACCENT, strokeWidth=0.5))
        vert = abs(a[0] - b[0]) < 1e-6
        mx, my = (X(a[0]) + X(b[0])) / 2, (Y(a[1]) + Y(b[1])) / 2
        if vert:   # rotated label beside the dimension line
            lab = Group(String(0, 0, dim["label"], fontSize=6, fontName="Helvetica", fillColor=ACCENT, textAnchor="middle"))
            lab.transform = (0, 1, -1, 0, mx - 2.5, my)
            d.add(lab)
        else:
            above = a[1] > (w["y1"] - 0.01)
            d.add(String(mx, my + (3 if above else -7), dim["label"], fontSize=6, fontName="Helvetica",
                         fillColor=ACCENT, textAnchor="middle"))
    for name, lv in (g.get("levels") or {}).items():
        if name == "FGL":
            continue
        d.add(String(X(x0) + 2, Y(lv) + 1.5, f"{name} {lv:+.3f}", fontSize=5.6, fontName="Helvetica", fillColor=STEEL))
    return d


# ------------------------------------------------------------------ helpers
def input_rows(inp: DesignInput, group: str) -> list[list]:
    rows = [["Parameter", "Value", "Unit", "Source / reference"]]
    for f in FIELDS:
        if f.group != group or (f.methods and inp.meta.method not in f.methods):
            continue
        fv = inp.values.get(f.key)
        val = "– (not given)" if fv is None or fv.value in (None, "") else fv.value
        rows.append([P(esc(f.label)), P(esc(val if isinstance(val, str) else fmt(float(val)))), f.unit,
                     P(esc(fv.source if fv else ""), SMALL)])
    return rows


def check_block(c: dict) -> list:
    out: list = []
    st = c["status"]
    head = Table([[P(f"<b>{esc(c['name'])}</b>", BODY), P(f"<b>{st.replace('_', ' ')}</b>",
                  ParagraphStyle("st", parent=CELL, textColor=STATUS_COL[st], alignment=1))]],
                 colWidths=[150 * mm, 25 * mm])
    head.setStyle(TableStyle([("BACKGROUND", (1, 0), (1, 0), STATUS_BG[st]), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                              ("LINEABOVE", (0, 0), (-1, 0), 0.6, INK), ("TOPPADDING", (0, 0), (-1, -1), 3),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    out.append(head)
    cl = c.get("clause")
    meta = f"Check {esc(c['check_id'])} · load case: {esc(c['load_case'])}"
    if cl:
        meta += f" · {esc(cl['standard'])} {esc(cl['edition'])}, {esc(cl['reference'])}"
    out.append(P(meta, SMALL))
    if c["steps"]:
        rows = [["Quantity", "Formula", "Substitution", "Result"]]
        for s in c["steps"]:
            rows.append([P(f"<b>{esc(s['symbol'])}</b> {esc(s['name'])}"), P(esc(s["formula"]), MONO),
                         P(esc(s["substitution"]), MONO), P(f"<b>{esc(fmt(s['value'], s['unit']))}</b>")])
        out.append(tbl(rows, [42 * mm, 52 * mm, 55 * mm, 26 * mm]))
    if c["demand"] is not None:
        sym = {"<=": "≤", ">=": "≥", "<": "<", ">": ">"}[c["comparator"]]
        u = c.get("utilisation")
        out.append(P(f"<b>Comparison:</b> {fmt(c['demand'], c['unit'])} {sym} {fmt(c['capacity'], c['unit'])}"
                     + (f" · utilisation {u:.0%}" if u is not None else "") + f" → <b>{st}</b>", BODY))
    e = c.get("explanation") or {}
    if st == "FAIL" and e.get("why"):
        out.append(P(esc(e["why"]), NOTE))
    if st == "NOT_CHECKED":
        out.append(P("Not checked: " + esc("; ".join(c["missing_inputs"])), NOTE))
    if st == "FAIL" and c["corrective_actions"]:
        out.append(P("Corrective actions: " + esc("; ".join(c["corrective_actions"])), NOTE))
    out.append(Spacer(1, 5))
    return [KeepTogether(out[:3]), *out[3:]]


def derived_rows(derived: list[dict], symbols: tuple[str, ...]) -> list[list]:
    rows = [["Quantity", "Formula", "Substitution", "Result", "Clause"]]
    for d in derived:
        if d["symbol"] in symbols:
            cl = d.get("clause") or {}
            rows.append([P(f"<b>{esc(d['symbol'])}</b> {esc(d['name'])}"), P(esc(d["formula"]), MONO),
                         P(esc(d["substitution"]), MONO), P(f"<b>{esc(fmt(d['value'], d['unit']))}</b>"),
                         P(esc(f"{cl.get('standard', '')} {cl.get('reference', '')}"), SMALL)])
    return rows


# ------------------------------------------------------------------ main
def build_report(inp: DesignInput, optimisation: Optional[dict] = None, scenario_notes: Optional[list[str]] = None,
                 git_sha: str = "", title_suffix: str = "") -> bytes:
    inp = with_derived(inp)
    res = run_design(inp)
    g = geometry(inp)
    checks = res["checks"]
    by_prefix = lambda *p: [c for c in checks if c["check_id"].startswith(p)]
    meta = res["meta"]
    h = input_hash(inp)
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%d %b %Y %H:%M IST")
    doc_no = f"{meta.get('project_number') or 'PRJ'}-{meta.get('tank_id') or 'TANK'}-FDN-CAL"
    buf = io.BytesIO()

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(STEEL)
        left = f"{doc_no} · Rev {meta.get('revision', '')}"
        right = f"{meta.get('project_name', '')} · Tank {meta.get('tank_id', '')}"
        room = 174 * mm - canvas.stringWidth(left, "Helvetica", 7) - 6 * mm
        if canvas.stringWidth(right, "Helvetica", 7) > room:       # keep the header on one line without overlap
            right = f"Tank {meta.get('tank_id', '')}"
        canvas.drawString(18 * mm, 287 * mm, left)
        canvas.drawRightString(192 * mm, 287 * mm, right)
        canvas.setStrokeColor(LINE)
        canvas.line(18 * mm, 285.5 * mm, 192 * mm, 285.5 * mm)
        canvas.drawString(18 * mm, 10 * mm, f"tankfound {__version__} · input SHA-256 {h[:16]}… · generated {now}")
        canvas.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm,
                            bottomMargin=16 * mm, title=f"Foundation calculation {meta.get('tank_id', '')}",
                            author="tankfound", subject="Tank foundation design calculation")
    s: list = []
    counts = res["summary"]["counts"]

    # ---------------- cover
    s += [Spacer(1, 30 * mm), P("<font color='#1d4e89'><b>ENGINEERING CALCULATION</b></font>", BODY), Spacer(1, 3),
          Paragraph(f"Foundation design: tank {esc(meta.get('tank_id', ''))}{esc(title_suffix)}",
                    ParagraphStyle("T", parent=H1, fontSize=20, leading=24)),
          P(esc(meta.get("project_name", "")), BODY), Spacer(1, 10)]
    s.append(tbl([["Document", doc_no], ["Revision", meta.get("revision", "")], ["Foundation method", next((m.label for m in METHODS if m.key == meta.get("method")), meta.get("method", ""))],
                  ["Generated", now], ["Engine", f"tankfound {__version__}{(' · git ' + git_sha[:8]) if git_sha else ''}"],
                  ["Input snapshot SHA-256", P(h, MONO)],
                  ["Result", P(f"PASS {counts['PASS']} · FAIL {counts['FAIL']} · NOT CHECKED {counts['NOT_CHECKED']}")]],
                 [45 * mm, 130 * mm], header=False, zebra=False))
    rd = res.get("readiness") or {}
    BADGE = {"ready": ("#1f7a4d", "#e3f3ea"), "confirm": ("#1d4e89", "#e6eef8"), "open": ("#8a5a00", "#fff4dc"),
             "estimate": ("#8a5a00", "#fff4dc"), "fail": ("#b42318", "#fdecea")}
    fg, bg = BADGE.get(rd.get("level", "estimate"))
    badge = Table([[Paragraph(f"<font color='{fg}' size='16'><b>{esc(rd.get('badge', ''))}</b></font>", BODY)],
                   [Paragraph(esc(rd.get("note", "")), NOTE)]], colWidths=[175 * mm])
    badge.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)), ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor(fg)),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    s += [Spacer(1, 8), badge,
          Spacer(1, 10), P("<b>Status of this document.</b> This calculation is produced by a deterministic engine from the "
                           "inputs listed in sections 4–7. PASS and FAIL follow the numbers; values marked ASSUMED in the "
                           "source column are placeholders to be replaced with project data. The readiness badge follows "
                           "the criteria on the next page.", NOTE), PageBreak()]

    # ---------------- design summary
    s += design_summary(inp, res, g)

    # ---------------- readiness
    s.append(Paragraph("Design readiness", H1))
    rows = [["", "Criterion", "Status"]]
    extra = []
    for i, it in enumerate(rd.get("items", []), start=1):
        rows.append(["✓" if it["ok"] else "✗", P(esc(it["item"]) + (" <font color='#3b4656'>(confirmed by the user)</font>" if it.get("user") else "")),
                     P(esc(it["detail"]), SMALL)])
        extra += [("TEXTCOLOR", (0, i), (0, i), STATUS_COL["PASS" if it["ok"] else "FAIL"]), ("FONT", (0, i), (0, i), "Helvetica-Bold", 9)]
    s.append(tbl(rows, [8 * mm, 85 * mm, 82 * mm], extra=extra))
    s.append(P("READY TO BUILD requires every row above. It states that the calculation is complete on project data; "
               "construction also follows the approved drawings, the specifications and site inspection.", NOTE))
    s.append(PageBreak())

    # ---------------- drawings
    s.append(Paragraph("Drawings", H1))
    s.append(P("Drawn to scale from the same geometry the checks use. Colours match the 3D model in the app. "
               "Dimensions in m unless noted; levels relative to finished ground level (FGL).", NOTE))
    d1 = DW.section(g)
    if d1:
        s.append(KeepTogether([Paragraph("D1. Cross-section at the tank shell, with reinforcement", H2), d1]))
    d2 = DW.plan(g)
    if d2:
        s.append(KeepTogether([Paragraph("D2. Plan", H2), d2]))
    d3, d4 = DW.anchor_detail(g), DW.soil_profile(g)
    cells = [[x for x in (d3, d4) if x]]
    if cells[0]:
        heads = [[Paragraph(t, H2) for t, x in (("D3. Anchor bolt detail", d3), ("D4. Soil profile", d4)) if x]]
        t = Table(heads + cells, colWidths=[87 * mm] * len(cells[0]))
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        s.append(t)
    sched = DW.rebar_schedule(g)
    if sched:
        s.append(Paragraph("D5. Reinforcement schedule", H2))
        rows = [["Mark", "Location", "Bar", "Number", "Total length (m)", "Weight (kg)"]] + [
            [r[0], P(esc(r[1])), r[2], P(esc(r[3]), SMALL), f"{r[4]:,.0f}", f"{r[5]:,.0f}"] for r in sched]
        rows.append(["", P("<b>Total</b>"), "", "", f"{sum(r[4] for r in sched):,.0f}", f"{sum(r[5] for r in sched):,.0f}"])
        s.append(tbl(rows, [12 * mm, 55 * mm, 14 * mm, 44 * mm, 25 * mm, 25 * mm]))
        s.append(P("Lengths exclude laps, development lengths, hooks and bends; the bending schedule is part of the "
                   "bar detailing. Weight at 0.00617 d² kg/m.", SMALL))
    s.append(PageBreak())

    # ---------------- 1 project
    s.append(Paragraph("1. Project information", H1))
    s.append(tbl([["Project", meta.get("project_name", "")], ["Project number", meta.get("project_number", "")],
                  ["Tank", meta.get("tank_id", "")], ["Revision", meta.get("revision", "")]], [45 * mm, 130 * mm],
                 header=False))
    # ---------------- 2 design basis
    s.append(Paragraph("2. Design basis", H1))
    basis = [f"Foundation method: <b>{esc(next((m.label for m in METHODS if m.key == meta.get('method')), meta.get('method')))}</b>.",
             "Status legend: PASS = numbers pass; FAIL = numbers fail; NOT CHECKED = input missing or check not applicable.",
             "Statuses are computed from the numbers by the engine; no status is typed in."]
    if meta.get("method_notes"):
        basis.append(f"Engineer's instructions: <i>{esc(meta['method_notes'])}</i>")
    for b_ in basis + [esc(n) for n in (scenario_notes or [])]:
        s.append(P("• " + b_, BODY))
    # ---------------- 3 standards
    s.append(Paragraph("3. Applicable standards and clauses", H1))
    rows = [["Standard", "Edition", "Clause", "Subject"]]
    for c in C.all_clauses():
        rows.append([c.standard, c.edition, P(esc(c.reference)), P(esc(c.title))])
    s.append(tbl(rows, [32 * mm, 24 * mm, 34 * mm, 85 * mm]))
    s.append(P("Each check in sections 9 to 18 shows the formula, the numbers put into it, the result and the clause "
               "it comes from.", SMALL))
    s.append(PageBreak())
    # ---------------- 4-7 inputs
    for num, title, groups in ((4, "Tank input data", ("tank", "product")), (5, "Vendor input data", ("vendor",)),
                               (6, "Geotechnical and site data", ("geotech", "seismic", "wind")),
                               (7, "Foundation dimensions and materials",
                                ("foundation", "raft", "piles", "ringbeam", "ringwall", "anchors"))):
        s.append(Paragraph(f"{num}. {title}", H1))
        for gk in groups:
            if len(input_rows(inp, gk)) == 1:
                continue                      # group not used by this foundation method
            s.append(Paragraph(dict(GROUPS)[gk], H2))
            s.append(tbl(input_rows(inp, gk), [55 * mm, 26 * mm, 14 * mm, 80 * mm]))
        if num == 4 and inp.shell_courses.rows:
            s.append(Paragraph("Shell courses (course 1 = bottom)", H2))
            rows = [["Course", "Height (m)", "Thickness (mm)", "CA (mm)"]] + [
                [str(i + 1), fmt(float(r["height_m"])), fmt(float(r["thickness_mm"])), fmt(float(r.get("ca_mm") or 0))]
                for i, r in enumerate(inp.shell_courses.rows)]
            s.append(tbl(rows, [25 * mm, 30 * mm, 30 * mm, 30 * mm]))
            s.append(P(f"Source: {esc(inp.shell_courses.source)}", SMALL))
        if num == 6 and inp.soil_layers.rows:
            s.append(Paragraph(TABLES["soil_layers"]["label"], H2))
            cols = TABLES["soil_layers"]["columns"]
            rows = [[P(f"<b>{esc(c[1])}</b>", SMALL) for c in cols]] + [
                [P(esc(r.get(c[0], "")), SMALL) for c in cols] for r in inp.soil_layers.rows]
            s.append(tbl(rows, [175 * mm / len(cols)] * len(cols)))
            s.append(P(f"Source: {esc(inp.soil_layers.source)}", SMALL))
        if num == 7:
            dr = DW.section(g)
            if dr:
                s.append(KeepTogether([Paragraph("Foundation cross-section at the shell (drawn from the engine geometry, "
                                                 "to scale)", H2),
                                       dr, P("See the legend under the drawing. Levels in m relative to FGL.", SMALL)]))
        s.append(PageBreak())
    # ---------------- 8 load combinations
    s.append(Paragraph("8. Load cases and combinations", H1))
    lf = lambda k: fmt(float(inp.values[k].value)) if k in inp.values and inp.values[k].value not in (None, "") else "–"
    s.append(tbl([["Case", "Loads", "Used for", "Factor / capacity increase"],
                  ["Operating", "DL (shell, roof, foundation, soil) + product at HL", "Bearing, footing, hoop, settlement",
                   f"service; ULS x {lf('lf_static')}"],
                  ["Hydrotest", "DL + water at hydrotest level", "Bearing, hoop", f"SBC x {lf('hydro_bearing_increase')}"],
                  ["Seismic", "DL + product + Mrw line load 1.273 Mrw/D²", "Bearing, footing, anchors, sliding, overturning",
                   f"SBC x {lf('seismic_bearing_increase')}; ULS x {lf('lf_seismic')}; anchors x {lf('lf_anchor')}"],
                  ["Wind (tank empty)", "Shell + roof + bottom, wind moment and shear, internal pressure uplift",
                   "Anchors, wind sliding", f"anchors x {lf('lf_anchor')}"],
                  ["Uplift", "MDS uplift vs foundation weight (buoyant below GWT)", "Global uplift", f"FS ≥ {lf('fs_uplift')}"]],
                 [26 * mm, 62 * mm, 47 * mm, 40 * mm]))
    # ---------------- 9 weights
    s.append(Paragraph("9. Tank weight calculations", H1))
    s.append(tbl(derived_rows(res["derived"], ("Ws", "Xs", "Wf", "gamma_L", "Wp")), [40 * mm, 45 * mm, 50 * mm, 22 * mm, 18 * mm]))
    # ---------------- 10 wind
    s.append(Paragraph("10. Wind calculations (IS 875 Part 3)", H1))
    s.append(tbl(derived_rows(res["derived"], ("Vz", "pz", "pd", "Fw", "Mw")), [40 * mm, 45 * mm, 50 * mm, 22 * mm, 18 * mm]))
    # ---------------- 11 seismic
    s.append(Paragraph("11. Seismic calculations (API 650 Annex E)", H1))
    s.append(tbl(derived_rows(res["derived"], ("Wi", "Wc", "Xi", "Xc", "Ti", "Tc", "Mrw", "Ms", "V", "wa", "J")),
                 [40 * mm, 45 * mm, 50 * mm, 22 * mm, 18 * mm]))
    s.append(PageBreak())
    sections = [(12, "Soil bearing capacity", ("BRG-",)), (13, "Settlement", ("SET-",)),
                (14, "Anchorage and uplift on anchors", ("ANCH-",)),
                (15, "Sliding and overturning", ("SEIS-SLIDE", "WIND-SLIDE", "OVT-")),
                (16, "Ringwall design", ("RW-", "RB-")),
                (17, "Footing, raft and pile design", ("FTG-", "RAFT-", "PILE-", "FOUNDATION")),
                (18, "Buoyancy and global uplift", ("UPL-",))]
    for num, title, pref in sections:
        s.append(Paragraph(f"{num}. {title}", H1))
        found = by_prefix(*pref)
        if not found:
            s.append(P("Not applicable to the selected foundation method.", NOTE))
        for c in found:
            s += check_block(c)
    # ---------------- 19 quantities
    s.append(Paragraph("19. Quantities", H1))
    q = res.get("quantities") or {}
    if q.get("lines"):
        rows = [["Item", "Quantity", "Basis"]] + [[l["item"], fmt(l["quantity"], l["unit"]), P(esc(l["basis"]), MONO)]
                                                  for l in q["lines"]]
        s.append(tbl(rows, [45 * mm, 30 * mm, 100 * mm]))
    else:
        s.append(P("Not calculated: " + esc(", ".join(q.get("missing", []))), NOTE))
    from ..design.costing import NICE, RATES, price
    pr = price(inp)
    if pr["breakdown"]:
        s.append(Paragraph("Cost estimate", H2))
        unit_of = {v[2]: v[1] for v in RATES.values()}
        key_of = {v[2]: k for k, v in RATES.items()}
        rows = [["Item", "Rate", "Rate source", "Amount"]]
        for item, amt in sorted(pr["breakdown"].items(), key=lambda kv: -kv[1]):
            fv = inp.values.get(key_of.get(item, ""))
            rows.append([NICE.get(item, item).capitalize(),
                         f"{float(fv.value):,.2f} {unit_of.get(item, '').replace('₹', 'Rs')}" if fv and fv.value is not None else "",
                         P(esc((fv.source if fv else "") or ""), MONO), f"Rs {amt:,.0f}"])
        rows.append(["Total priced", "", "", f"Rs {pr['total']:,.0f}"])
        s.append(tbl(rows, [38 * mm, 34 * mm, 78 * mm, 25 * mm]))
        if pr["unpriced"]:
            s.append(P("Not priced (no rate given): " + esc(", ".join(NICE.get(u, u) for u in pr["unpriced"])) + ".", NOTE))
        s.append(P("Rates as entered or suggested; formwork, dewatering, GST and contingencies are included only "
                   "if they are in the rates.", NOTE))
    s.append(PageBreak())
    # ---------------- 20 summary
    s.append(Paragraph("20. PASS / FAIL summary", H1))
    rows = [["Check", "Load case", "Demand", "Limit", "Util.", "Status"]]
    style_extra = []
    for i, c in enumerate(checks, start=1):
        rows.append([P(esc(c["name"])), P(esc(c["load_case"]), SMALL), fmt(c["demand"], c["unit"]),
                     fmt(c["capacity"], c["unit"]), f"{c['utilisation']:.0%}" if c.get("utilisation") is not None else "–",
                     c["status"].replace("_", " ")])
        style_extra += [("TEXTCOLOR", (5, i), (5, i), STATUS_COL[c["status"]]), ("FONT", (5, i), (5, i), "Helvetica-Bold", 7.2),
                        ("BACKGROUND", (5, i), (5, i), STATUS_BG[c["status"]])]
    s.append(tbl(rows, [64 * mm, 25 * mm, 25 * mm, 25 * mm, 13 * mm, 23 * mm], extra=style_extra))
    s.append(P(f"Totals: PASS {counts['PASS']}, FAIL {counts['FAIL']}, NOT CHECKED "
               f"{counts['NOT_CHECKED']}. {esc(res['summary']['note'])}", NOTE))
    # ---------------- 21 optimisation
    s.append(Paragraph("21. Design optimisation history", H1))
    if optimisation:
        for line in optimisation.get("narrative", []):
            s.append(P("• " + esc(line), BODY))
        if optimisation.get("changes"):
            rows = [["Design variable", "Trial value", "Optimised value"]] + [
                [esc(k), fmt(v["from"]), fmt(v["to"])] for k, v in optimisation["changes"].items()]
            s.append(tbl(rows, [70 * mm, 40 * mm, 40 * mm]))
        if optimisation.get("ranking"):
            s.append(Paragraph("Best candidates (objective: %s)" % esc(optimisation.get("objective", "")), H2))
            keys = [k for k in optimisation["ranking"][0] if k != "value"]
            lab = {f.key: f"{f.label} ({f.unit})" for f in FIELDS}
            rows = [["Rank"] + [P(esc(lab.get(k, k)), SMALL) for k in keys] + ["Objective"]] + [
                [str(i + 1)] + [fmt(r.get(k)) for k in keys] + [fmt(r["value"])]
                for i, r in enumerate(optimisation["ranking"])]
            w_ = 120 * mm / max(len(keys), 1)
            s.append(tbl(rows, [15 * mm] + [w_] * len(keys) + [40 * mm]))
        for alt in optimisation.get("alternatives", []):
            s.append(P("• " + esc(alt), BODY))
    else:
        s.append(P("No optimisation run is attached to this calculation.", NOTE))
    # ---------------- 22 outstanding
    s.append(Paragraph("22. Outstanding engineering issues", H1))
    issues = list(res["warnings"])
    issues += [f"{c['name']}: FAIL" for c in checks if c["status"] == "FAIL"]
    issues += [f"{c['name']}: {'; '.join(c['missing_inputs'])}" for c in checks if c["status"] == "NOT_CHECKED"]
    for i in issues or ["None."]:
        s.append(P("• " + esc(i), BODY))
    # ---------------- 23 assumptions
    s.append(Paragraph("23. Assumptions and limitations", H1))
    assumed = [f"{f.label}: {inp.values[f.key].value} {f.unit} ({inp.values[f.key].source})" for f in FIELDS
               if f.key in inp.values and "ASSUMED" in (inp.values[f.key].source or "").upper()]
    for t_ in (inp.shell_courses, inp.soil_layers):
        if "ASSUMED" in t_.source.upper():
            assumed.append(t_.source)
    lims = [
        "Seismic spectral coefficients Ai, Ac are inputs; the mapping from IS 1893 / API Annex E is not computed by the engine.",
        "Wind load uses a uniform design pressure at the tank top over the projected shell area (conservative).",
    ] + METHOD_LIMITS.get(inp.meta.method, []) + [
        "Settlement: Boussinesq stresses under a flexible circle; immediate settlement by a layered (Steinbrenner) sum "
        "with rigid base below the last layer when per-layer Es is given, otherwise a half-space upper bound; "
        "consolidation by 1-D theory per sublayer. Settlement results are estimates pending geotechnical acceptance.",
        "Anchor concrete capacity per ACI 318-19 Ch. 17 for cast-in headed anchors; f'c = 0.8 fck. In a ringwall the wall is "
        "a member with two free edges and anchor reinforcement is the vertical wall bars within 0.5 hef of the anchor, "
        "assumed fully developed both sides of the breakout surface (to be detailed). In a raft only the outer edge "
        "limits breakout and no anchor reinforcement is assumed.",
        "IS 456 Table 19 tau_c values and all clause references are transcribed for verification, not taken as authority.",
    ]
    s.append(Paragraph("Assumed input values (replace with project data)", H2))
    for a_ in assumed or ["None."]:
        s.append(P("• " + esc(a_), SMALL))
    s.append(Paragraph("Method limitations", H2))
    for l_ in lims:
        s.append(P("• " + esc(l_), SMALL))
    # ---------------- 24 fixes
    s.append(Paragraph("24. Fixes and suggested values", H1))
    fails = [c for c in checks if c["status"] == "FAIL"]
    if not fails:
        s.append(P("No check fails: no fix is needed.", NOTE))
    else:
        from ..design.suggest import suggest
        rows = [["Failing check", "Fix"]]
        for sg in suggest(inp):
            lines = [f"<b>{esc(o.get('text', o['variable']))}</b>"
                     + (f": this check then at {o['check_after']['utilisation']:.0%}"
                        if (o.get("check_after") or {}).get("utilisation") is not None else "")
                     + ("; no other check fails because of it" if not o.get("new_failures")
                        else "; but then fails: " + esc(", ".join(o["new_failures"])))
                     for o in sg.get("options") or []]
            lines += [esc(t) for t in sg.get("targets") or []]
            if not lines and sg.get("message"):
                lines.append(esc(sg["message"]))
            rows.append([P(esc(sg["name"]), SMALL), P("<br/>".join(lines) or "-", SMALL)])
        s.append(tbl(rows, [60 * mm, 115 * mm]))
        s.append(P("Each value was found by trying the sizes in order (least steel or smallest change first), rerunning the "
                   "check with each, and then rerunning every check with the passing value. Bar spacings respect IS 456 "
                   "26.3.2 and 26.3.3 / 32.5. Where no design value can fix a check, the value the ground or the input "
                   "has to reach is given instead.", SMALL))
    # ---------------- 25 screening and scope
    s.append(Paragraph("25. Site screening and items checked by others", H1))
    s.append(Paragraph("Site screening", H2))
    rows = [["Item", "Further work", "Reason"]]
    for it in res.get("screening") or []:
        rows.append([P(esc(it["item"]), SMALL), P("Needed" if it["needed"] else "Not needed", SMALL),
                     P(esc(it["reason"]), SMALL)])
    s.append(tbl(rows, [40 * mm, 25 * mm, 110 * mm]))
    s.append(Paragraph("Not calculated in this report", H2))
    rows = [["Item", "Reference", "By", "Note"]]
    for it in res.get("scope") or []:
        rows.append([P(esc(it["item"]), SMALL), P(esc(it["ref"]), SMALL), P(esc(it["by"]), SMALL),
                     P(esc(it["note"] or "-"), SMALL)])
    s.append(tbl(rows, [55 * mm, 35 * mm, 32 * mm, 53 * mm]))
    if inp.meta.improvement:
        s += ground_improvement_section(inp)
    doc.build(s, onFirstPage=on_page, onLaterPages=on_page)
    return append_drawing_sheets(inp, buf.getvalue(), res)


def append_drawing_sheets(inp: DesignInput, report: bytes, res: Optional[dict] = None) -> bytes:
    """Add the construction drawing sheets (plan, anchor bolts, sections) as A3 pages at the end of the report."""
    from .sheetset import build_sheet_pdf, supported
    try:
        if not supported(inp):
            return report
        sheets = build_sheet_pdf(inp, res)
        from pypdf import PdfReader, PdfWriter
    except Exception:
        return report
    w = PdfWriter()
    for src in (report, sheets):
        for pg in PdfReader(io.BytesIO(src)).pages:
            w.add_page(pg)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def ground_improvement_section(inp: DesignInput) -> list:
    """26. Ground improvement: what is missing on the present ground, the zone to treat and how."""
    from ..design.improvement import guide
    g = json.loads(json.dumps(guide(inp, inp.meta.improvement or {}), ensure_ascii=False)
                   .replace("m³", "m3").replace("m²", "m2"))         # the report font has no superscripts
    s: list = [PageBreak(), Paragraph("26. Ground improvement: what to do", H1),
               P("The same foundation is checked on the present ground and on the improved ground. The pressures from "
                 "the tank stay the same; the treatment raises what the ground can carry and reduces settlement. "
                 "The specialist contractor designs the treatment to reach these targets.", NOTE),
               Paragraph("Targets", H2)]
    s += [P("• " + esc(t)) for t in g["targets"]]
    if g.get("compare"):
        s.append(Paragraph("How much is missing on the present ground", H2))
        rows = [["Item", "Present", "Limit now", "Short by", "Improved", "Limit after"]]
        for r in g["compare"]:
            u = r["unit"]
            rows.append([P(esc(r["item"]), SMALL), f"{r['now']:,.1f} {u}",
                         f"{r['limit_now']:,.1f} {u}" if r.get("limit_now") is not None else "-",
                         f"{r['short']:,.1f} {u}" if r["short"] > 0 else "none", f"{r['after']:,.1f} {u}",
                         f"{r['needed']:,.1f} {u}"])
        s.append(tbl(rows, [55 * mm, 22 * mm, 22 * mm, 26 * mm, 24 * mm, 24 * mm]))
    if g.get("soil"):
        s.append(Paragraph("Soil properties the treatment must reach", H2))
        rows = [["Layer", "Property", "Now", "Needed", "Change"]] + [
            [P(esc(r["layer"]), SMALL), r["item"], f"{r['now']:g} {'' if r['unit'] == '-' else r['unit']}",
             f"{r['needed']:g} {'' if r['unit'] == '-' else r['unit']}", r["change"]] for r in g["soil"]]
        s.append(tbl(rows, [50 * mm, 40 * mm, 30 * mm, 30 * mm, 25 * mm]))
    z = g.get("zone")
    if z:
        s.append(KeepTogether([Paragraph("D6. Zone to treat", H2), DW.treated_zone(z)]))
        rows = [["Measurement", "Value"]] + [[a, b] for a, b in (
            ("Diameter of treated zone", f"{z['diameter']:.2f} m"), ("Plan area", f"{z['area']:.1f} m2"),
            ("Tank diameter", f"{z['tank_diameter']:.2f} m"),
            ("Outer diameter of the foundation", f"{z['outer_foundation_diameter']:.2f} m"),
            ("Beyond the foundation edge", f"{z['beyond_edge']:.2f} m each side"),
            ("Top of treated zone", f"{z['top_level']:+.3f} m"), ("Bottom of treated zone", f"{z['bottom_level']:+.3f} m"),
            ("Treated thickness", f"{z['thickness']:.2f} m"), ("Treated volume", f"{z['volume']:,.0f} m3"))]
        s.append(tbl(rows, [80 * mm, 60 * mm]))
        s.append(P(f"Depth: {esc(z['depth_basis'])}. {esc(z['note'])}", SMALL))
    s.append(Paragraph("Ways to do it, with the quantities for this tank", H2))
    for m in g["methods"]:
        block = [P(f"<b>{esc(m['name'])}</b> ({esc(m['code'])}): {esc(m['what'])} <i>{esc(m['when'])}</i>")]
        if m.get("quantities"):
            block.append(tbl([["Item", "Value"]] + [[P(esc(q["label"]), SMALL), P(esc(q["value"]), SMALL)]
                                                     for q in m["quantities"]], [55 * mm, 120 * mm]))
        s.append(KeepTogether(block))
    s.append(Paragraph("Step by step", H2))
    s += [P(f"{i}. <b>{esc(st['title'])}</b>: {esc(st['text'])}") for i, st in enumerate(g["steps"], start=1)]
    return s



def explanations_block(inp: DesignInput) -> list:
    """Engineer's explanations accepted for failing checks, with the inputs each one changed."""
    ex = list(inp.meta.explanations or [])
    if not ex:
        return []
    def fv(x):
        return f"{x:g}" if isinstance(x, (int, float)) else esc(str(x if x is not None else "-"))
    rows = [["Cause", "Explanation (as written)", "Inputs changed"]]
    for e in ex:
        rows.append([P(esc(e.get("cause", ""))), P(f"{esc(e.get('text', ''))} <font color='#3b4656'>({esc(e.get('date', ''))})</font>"),
                     P("<br/>".join(f"{esc(c['label'])}: {fv(c['from'])} &rarr; {fv(c['to'])} {esc(c.get('unit', ''))}"
                                    for c in e.get("changes", [])))])
    return [Spacer(1, 6), Paragraph("Engineer's explanations used in this design", H2),
            P("Each explanation gave a value or basis a check depends on; the app set that input, recorded the "
              "explanation as its source and re-checked the whole design. The results in this report are those checks."),
            tbl(rows, [32 * mm, 85 * mm, 58 * mm])]


def design_summary(inp: DesignInput, res: dict, g: dict) -> list:
    """One page with the final design: what was chosen, every main size, bars, bolts, ground, results, quantities."""
    out: list = [Paragraph("Design summary", H1)]
    v = {k: fv.value for k, fv in inp.values.items()}
    num = lambda k: (float(v[k]) if v.get(k) not in (None, "") else None)
    mm_ = lambda x: f"{x * 1000:,.0f} mm"
    m_ = lambda x: f"{x:,.2f} m"
    method = next((m.label for m in METHODS if m.key == inp.meta.method), inp.meta.method)
    checks = res["checks"]
    fails = [c for c in checks if c["status"] == "FAIL"]
    rated = [c for c in checks if c.get("utilisation") is not None and c["status"] != "NOT_CHECKED"]
    gov = max(rated, key=lambda c: c["utilisation"]) if rated else None
    out.append(P(f"<b>Foundation:</b> {esc(method)}. <b>Result:</b> PASS {res['summary']['counts'].get('PASS', 0)}, "
                 f"FAIL {res['summary']['counts'].get('FAIL', 0)}, NOT CHECKED {res['summary']['counts'].get('NOT_CHECKED', 0)}."
                 + (f" <b>Governing check:</b> {esc(gov['name'])}, {gov['utilisation'] * 100:.0f}% of its limit "
                    f"({gov['demand']:.4g} {esc(gov['comparator'])} {gov['capacity']:.4g} {esc(gov['unit'])})." if gov else ""), BODY))
    if fails:
        out.append(P("<b>Must be fixed before building:</b> " + "; ".join(
            f"{esc(c['name'])} ({c['demand']:.4g} vs {c['capacity']:.4g} {esc(c['unit'])})" for c in fails[:8])
            + ". Section 24 gives the fixes and suggested values.", BODY))
    rows = [["Item", "Size / value", "Item", "Size / value"]]
    pairs: list[tuple[str, str]] = []
    for k, lab in (("D", "Tank diameter"), ("H_shell", "Shell height"), ("HL", "Design liquid height"),
                   ("rho", "Liquid density")):
        if num(k) is not None:
            pairs.append((lab, f"{num(k):g} {'kg/m3' if k == 'rho' else 'm'}"))
    rings = {r["name"]: r for r in g.get("rings", [])}
    wall, ftg, raft, pcc = rings.get("ringwall"), rings.get("footing"), rings.get("raft"), rings.get("PCC")
    if wall:
        pairs += [("Ringwall thickness", mm_(wall["r_out"] - wall["r_in"])),
                  ("Ringwall inner / outer dia", f"{mm_(2 * wall['r_in'])} / {mm_(2 * wall['r_out'])}"),
                  ("Ringwall centre-line dia", mm_(wall["r_in"] + wall["r_out"])),
                  ("Ringwall height", mm_(wall["y1"] - wall["y0"])),
                  ("Top of ringwall above FGL", mm_(wall["y1"]))]
    if ftg:
        pairs += [("Footing width x thickness", f"{mm_(ftg['r_out'] - ftg['r_in'])} x {mm_(ftg['y1'] - ftg['y0'])}"),
                  ("Footing inner / outer dia", f"{mm_(2 * ftg['r_in'])} / {mm_(2 * ftg['r_out'])}")]
        if wall:
            pairs.append(("Footing projection inner / outer", f"{mm_(wall['r_in'] - ftg['r_in'])} / {mm_(ftg['r_out'] - wall['r_out'])}"))
    if raft:
        pairs += [("Raft diameter x thickness", f"{mm_(2 * raft['r_out'])} x {mm_(raft['y1'] - raft['y0'])}")]
    if num("Df") is not None:
        pairs.append(("Founding depth below FGL", m_(num("Df"))))
    if pcc:
        pairs.append(("PCC (lean concrete)", f"{mm_(pcc['y1'] - pcc['y0'])} thick, dia {mm_(2 * pcc['r_out'])}"))
    if num("fck"):
        pairs.append(("Concrete / steel", f"M{num('fck'):g} / Fe{num('fy') or 0:g}"))
    if num("cover"):
        pairs.append(("Clear cover", f"{num('cover'):g} mm"))
    rb = g.get("rebar") or {}
    if rb.get("hoop_label"):
        pairs.append(("Ringwall hoops", rb["hoop_label"]))
    if rb.get("vertical"):
        pairs.append(("Ringwall verticals", rb["vertical"].get("label", "")))
    if rb.get("footing_radial"):
        pairs.append(("Footing bottom bars", rb["footing_radial"].get("label", "")))
    if num("dist_bar_dia") and num("dist_spacing"):
        pairs.append(("Footing distribution bars", f"T{num('dist_bar_dia'):g} @ {num('dist_spacing'):g}"))
    an = g.get("anchors") or {}
    if an.get("n"):
        pairs += [("Anchor bolts", f"{an['n']} x M{an['dia'] * 1000:.0f} on {mm_(2 * an['radius'])} bolt circle"),
                  ("Anchor embedment / head plate", f"{mm_(top_of(g) - an['y_bottom'])} / {an.get('plate', 0) * 1000:.0f} mm square")]
    if num("sbc_net") is not None:
        pairs.append(("Design net SBC", f"{num('sbc_net'):g} kPa ({esc(str(v.get('sbc_basis') or '-'))})"))
    im = (g.get("ground") or {}).get("improved")
    if im:
        edge = max(r["r_out"] for r in g["rings"] if r["kind"] == "concrete")
        pairs += [("Ground improvement zone", f"dia {mm_(2 * im['r'])} ({mm_(im['r'] - edge)} beyond the footing)"),
                  ("Improvement depth / target", f"{mm_(im['y1'] - im['y0'])} below founding level / net SBC {im['sbc_net']:g} kPa")]
    for i in range(0, len(pairs), 2):
        a = pairs[i]
        b = pairs[i + 1] if i + 1 < len(pairs) else ("", "")
        rows.append([P(esc(a[0])), P(esc(a[1])), P(esc(b[0])), P(esc(b[1]))])
    out.append(tbl(rows, [38 * mm, 50 * mm, 38 * mm, 49 * mm]))
    out += explanations_block(inp)
    q = (res.get("quantities") or {}).get("lines", [])
    if q:
        out += [Spacer(1, 6), Paragraph("Quantities", H2)]
        out.append(tbl([["Item", "Quantity", "Unit"]] + [[P(esc(l["item"])), f"{l['quantity']:,.2f}", l["unit"]] for l in q[:12]],
                       [100 * mm, 40 * mm, 35 * mm]))
    close = sorted([c for c in rated if c["status"] == "PASS"], key=lambda c: -c["utilisation"])[:5]
    if close:
        out += [Spacer(1, 6), Paragraph("Checks closest to their limit", H2)]
        out.append(tbl([["Check", "Demand", "Limit", "Used"]] + [[P(esc(c["name"])), f"{c['demand']:.4g} {c['unit']}",
                       f"{c['capacity']:.4g} {c['unit']}", f"{c['utilisation'] * 100:.0f}%"] for c in close],
                       [85 * mm, 32 * mm, 32 * mm, 26 * mm]))
    out.append(P("Every size above is the one used in the checks, the 3D model and the drawings. Sections 4 to 7 list "
                 "every input with its source; sections 9 to 18 show each calculation step by step.", NOTE))
    out.append(PageBreak())
    return out


def top_of(g: dict) -> float:
    return max((r["y1"] for r in g.get("rings", []) if r["kind"] == "concrete"), default=0.0)
