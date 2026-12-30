"""PDF of the calculation in contractor's calculation-sheet format (sections A.1 to 9.4), every page under a
boxed header with the tank, title, revision and "page x of y". Renders design.calcsheet.build(); every number and
every status comes from the engine."""
from __future__ import annotations

import datetime as dt
import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..design.calcsheet import build
from ..design.run import DesignInput
from .pdf import BODY, CELL, H1, H2, INK, LINE, MONO, NOTE, SMALL, STATUS_BG, STATUS_COL, STEEL, esc, explanations_block, fmt, tbl

W = 186 * mm


def _v(x: Any, unit: str = "") -> str:
    if isinstance(x, (int, float)):
        return fmt(float(x), unit)
    return esc(f"{x} {unit}".strip()) if x not in (None, "") else "–"


def _lines_table(lines: list[dict]) -> Table:
    rows = [["Item", "Formula and substitution", "Value", "Reference"]]
    for l in lines:
        f = esc(l["formula"]) + (f"<br/><font color='#3b4656'>{esc(l['sub'])}</font>" if l.get("sub") else "")
        if l.get("note"):
            f += f"<br/><i><font color='#3b4656'>{esc(l['note'])}</font></i>"
        rows.append([Paragraph(f"<b>{esc(l['symbol'])}</b> {esc(l['item'])}" if l.get("symbol") else esc(l["item"]),
                               CELL),
                     Paragraph(f, MONO), Paragraph(f"<b>{_v(l['value'], l['unit'])}</b>", CELL),
                     Paragraph(esc(l.get("ref") or ""), CELL)])
    return tbl(rows, [52 * mm, 84 * mm, 26 * mm, 24 * mm])


def _check(c: dict) -> list:
    st = c["status"]
    out: list = []
    head = Table([[Paragraph(f"<b>{esc(c['id'])} · {esc(c['name'])}</b>", BODY),
                   Paragraph(f"<b>{st.replace('_', ' ')}</b>",
                             ParagraphStyle("st", parent=CELL, textColor=STATUS_COL[st], alignment=1))]],
                 colWidths=[W - 26 * mm, 26 * mm])
    head.setStyle(TableStyle([("BACKGROUND", (1, 0), (1, 0), STATUS_BG[st]), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                              ("LINEABOVE", (0, 0), (-1, 0), 0.6, INK), ("TOPPADDING", (0, 0), (-1, -1), 3),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    out.append(head)
    if c["steps"]:
        out.append(_lines_table(c["steps"]))
    if c["demand"] is not None:
        sym = {"<=": "≤", ">=": "≥", "<": "<", ">": ">"}[c["comparator"]]
        out.append(Paragraph(f"<b>Check:</b> {fmt(c['demand'], c['unit'])} {sym} {fmt(c['capacity'], c['unit'])} "
                             f"({esc(c['case'])}{', ' + esc(c['ref']) if c['ref'] else ''}) → <b>{st}</b>", BODY))
    if c["missing"]:
        out.append(Paragraph("Not checked: " + esc("; ".join(c["missing"])), NOTE))
    if st == "FAIL" and c["actions"]:
        out.append(Paragraph("To make it pass: " + esc("; ".join(c["actions"])), NOTE))
    out.append(Spacer(1, 5))
    return [KeepTogether(out[:2]), *out[2:]]


def _story(r: dict, title: str, inp: DesignInput | None = None) -> list:
    story: list = [Paragraph(esc(title), H1)]
    c = r["counts"]
    story.append(Paragraph(f"Ringwall with footing. Checks: <b>{c['PASS']} PASS</b>, <b>{c['FAIL']} FAIL</b>, "
                           f"<b>{c['NOT_CHECKED']} NOT CHECKED</b>.", BODY))
    if r["failing"]:
        rows = [["Check", "Value", "Limit"]] + [[Paragraph(f"{esc(f['id'])} · {esc(f['name'])}", CELL),
                                                 fmt(f["demand"], f["unit"]), fmt(f["capacity"], f["unit"])]
                                                for f in r["failing"]]
        story += [Spacer(1, 4), Paragraph("Checks that fail", H2), tbl(rows, [120 * mm, 33 * mm, 33 * mm])]
    if inp is not None:
        story += explanations_block(inp)
    if r["comparison"]:
        story += [Spacer(1, 4), Paragraph("Issued calculation compared with this calculation", H2),
                  Paragraph("Same = within 3%. Where the values differ, the last column says why.", SMALL)]
        rows = [["Item", "Page", "Issued", "This calculation", "", "Why they differ"]]
        st = []
        for i, x in enumerate(r["comparison"], start=1):
            rows.append([Paragraph(esc(x["item"]), CELL), x["page"], fmt(x["issued"], x["unit"]),
                         fmt(x["ours"], x["unit"]), "same" if x["same"] else "differs",
                         Paragraph(esc(x["why"]), CELL)])
            st.append(("TEXTCOLOR", (4, i), (4, i), STATUS_COL["PASS"] if x["same"] else STATUS_COL["FAIL"]))
        story.append(tbl(rows, [44 * mm, 10 * mm, 24 * mm, 24 * mm, 13 * mm, 71 * mm], extra=st))
    for s in r["sections"]:
        story.append(Paragraph(f"{esc(s['no'])}  {esc(s['title'])}", H1))
        if s.get("note"):
            story.append(Paragraph(esc(s["note"]), NOTE))
        if s["lines"]:
            story += [_lines_table(s["lines"]), Spacer(1, 4)]
        for ch in s["checks"]:
            story += _check(ch)
    return story


def build_calcsheet_pdf(inp: DesignInput) -> bytes:
    r = build(inp)
    tank = r["tank_id"] or "Storage tank"
    d = inp.values.get("D")
    title = (f"Foundation design calculation: {tank} ({float(d.value):g} m dia.)"
             if d is not None and d.value not in (None, "") else f"Foundation design calculation: {tank}")
    rev = r["revision"] or "-"

    def render(total: str) -> bytes:
        def header(canvas, doc):
            canvas.saveState()
            x0, y0, w, h = 12 * mm, A4[1] - 24 * mm, A4[0] - 24 * mm, 14 * mm
            canvas.setStrokeColor(INK)
            canvas.setLineWidth(0.6)
            canvas.rect(x0, y0, w, h)
            canvas.line(x0, y0 + h / 2, x0 + w, y0 + h / 2)
            canvas.line(x0 + w - 60 * mm, y0, x0 + w - 60 * mm, y0 + h)
            canvas.setFont("Helvetica-Bold", 8.5)
            canvas.drawString(x0 + 3 * mm, y0 + h / 2 + 2.3 * mm, (r["project"] or "Tank foundation design")[:90])
            canvas.setFont("Helvetica", 8)
            canvas.drawString(x0 + 3 * mm, y0 + 2.3 * mm, title[:95])
            canvas.drawString(x0 + w - 57 * mm, y0 + h / 2 + 2.3 * mm, f"Rev. {rev}   {dt.date.today():%d-%m-%Y}")
            canvas.drawString(x0 + w - 57 * mm, y0 + 2.3 * mm, f"Page {doc.page} of {total}")
            canvas.setFont("Helvetica", 6.5)
            canvas.setFillColor(STEEL)
            canvas.drawString(12 * mm, 8 * mm, "Calculation in sheet format. Every value and PASS / FAIL is computed "
                                               "by the engine from the inputs shown.")
            canvas.restoreState()
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=29 * mm,
                                bottomMargin=14 * mm, title=title, author="Tank foundation design")
        doc.build(_story(r, title, inp), onFirstPage=header, onLaterPages=header)
        return buf.getvalue()

    first = render("?")
    from pypdf import PdfReader
    return render(str(len(PdfReader(io.BytesIO(first)).pages)))
