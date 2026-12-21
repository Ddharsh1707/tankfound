"""Excel export of inputs, checks, calculation steps and quantities."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..design.run import DesignInput, run_design
from ..design.schema import FIELDS, GROUPS

FILL = {"PASS": "E3F3EA", "FAIL": "FDECEA", "REVIEW": "FDF3DD", "NOT_CHECKED": "EEF0F3"}


def _sheet(wb, title, header, rows, widths):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    return ws


def build_workbook(inp: DesignInput) -> bytes:
    res = run_design(inp)
    wb = Workbook()
    wb.remove(wb.active)
    gl = dict(GROUPS)
    _sheet(wb, "Inputs", ["Group", "Parameter", "Key", "Value", "Unit", "Source", "Verified"],
           [[gl[f.group], f.label, f.key, (inp.values[f.key].value if f.key in inp.values else None), f.unit,
             (inp.values[f.key].source if f.key in inp.values else ""),
             "yes" if f.key in inp.values and inp.values[f.key].verified else "no"] for f in FIELDS],
           [26, 46, 20, 14, 10, 60, 9])
    ws = _sheet(wb, "Checks", ["Check", "Name", "Load case", "Demand", "Limit", "Unit", "Utilisation", "Status",
                               "Clause", "Explanation"],
                [[c["check_id"], c["name"], c["load_case"], c["demand"], c["capacity"], c["unit"], c["utilisation"],
                  c["status"], (c["clause"]["standard"] + " " + c["clause"]["reference"]) if c.get("clause") else "",
                  c["explanation"]["headline"]] for c in res["checks"]],
                [16, 44, 14, 12, 12, 8, 11, 13, 24, 80])
    for row in ws.iter_rows(min_row=2):
        st = row[7].value
        row[7].fill = PatternFill("solid", fgColor=FILL.get(st, "FFFFFF"))
        if row[6].value is not None:
            row[6].number_format = "0%"
    _sheet(wb, "Calculation steps", ["Check", "Symbol", "Quantity", "Formula", "Substitution", "Value", "Unit"],
           [[c["check_id"], s["symbol"], s["name"], s["formula"], s["substitution"], s["value"], s["unit"]]
            for c in res["checks"] for s in c["steps"]] +
           [["(derived)", d["symbol"], d["name"], d["formula"], d["substitution"], d["value"], d["unit"]]
            for d in res["derived"]],
           [16, 12, 36, 44, 52, 14, 9])
    q = res.get("quantities") or {}
    _sheet(wb, "Quantities", ["Item", "Quantity", "Unit", "Basis"],
           [[l["item"], l["quantity"], l["unit"], l["basis"]] for l in q.get("lines", [])], [30, 14, 8, 60])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
