"""Construction drawing set in the layout of a typical EPC tank foundation detail drawing:

  Sheet 1  FOUNDATION PLAN with tank coordinates, settlement tables and bill of quantities
  Sheet 2  ANCHOR BOLT PLAN and ANCHOR BOLT DETAIL
  Sheet 3  SECTION 1-1 through the tank, DETAIL-A (ringwall with reinforcement), SECTION 2-2, bar schedule

Each sheet is an A1 frame drawn at paper size (1 drawing unit = 1 mm on paper). Every view is drawn to the scale
written under it and every dimension figure is the real size in mm. The right-hand panel carries notes, legends,
clear covers, the revision table and the title block.

Sizes, levels, bars, bolts and quantities come from the design input and the engine (geometry model, checks,
quantities). Title-block text, elevations, coordinates and extra notes come from meta.drawing exactly as the user
typed them. Nothing is added that the user or the engine did not give: a box without data says so.
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any, Optional

from ..design.geometry import geometry
from ..design.run import DesignInput
from .cad import Dxf, _a
from .drawings import rebar_schedule

A1W, A1H = 841.0, 594.0
PANEL_X = 646.0          # right-hand panel (notes and title block) from here to the inner border
BORDER = 10.0
M = 1000.0


# ---------------------------------------------------------------- helpers

class Page:
    """One A1 sheet placed at (x0, 0) in the DXF; all coordinates in paper mm from the sheet's lower left."""

    def __init__(self, d: Dxf, x0: float):
        self.d, self.x0 = d, x0

    def P(self, x, y):
        return (self.x0 + x, y)

    def line(self, layer, a, b):
        self.d.line(layer, self.P(*a), self.P(*b))

    def poly(self, layer, pts, closed=False):
        self.d.poly(layer, [self.P(*p) for p in pts], closed)

    def rect(self, layer, x0, y0, x1, y1):
        self.d.rect(layer, self.x0 + x0, y0, self.x0 + x1, y1)

    def circle(self, layer, c, r):
        self.d.circle(layer, self.P(*c), r)

    def solid(self, layer, x0, y0, x1, y1):
        self.d.solid(layer, self.x0 + x0, y0, self.x0 + x1, y1)

    def tri(self, layer, a, b, c):
        self.d.tri(layer, self.P(*a), self.P(*b), self.P(*c))

    def text(self, p, h, s, align="left", rot=0.0, valign="base", layer="TEXT"):
        self.d.text(layer, self.P(*p), h, s, align, rot, valign)

    def title(self, x, y, s, scale_txt=None, h=6.0):
        """View title, underlined, with the scale under it."""
        self.text((x, y), h, s, "center")
        w = len(_a(s)) * h * 0.78
        self.line("TEXT", (x - w / 2, y - 1.6), (x + w / 2, y - 1.6))
        if scale_txt:
            self.text((x, y - 7), 3.0, scale_txt, "center")

    # dimensions (paper coordinates, real-size label)
    def dim_h(self, xa, xb, y_obj, y, label, h=2.8):
        if abs(xb - xa) < 0.3:
            return
        s = 1 if y >= y_obj else -1
        for x in (xa, xb):
            self.line("DIM", (x, y_obj + s * 1.0), (x, y + s * 1.5))
            self.line("DIM", (x - 0.9, y - 0.9), (x + 0.9, y + 0.9))
        self.line("DIM", (xa, y), (xb, y))
        if abs(xb - xa) > len(_a(label)) * h * 0.82:
            self.text(((xa + xb) / 2, y + 0.8), h, label, "center", valign="bottom", layer="DIM")
        else:
            self.text((max(xa, xb) + 1.5, y + 0.8), h, label, "left", valign="bottom", layer="DIM")

    def dim_v(self, x, ya, yb, x_obj, label, h=2.8):
        if abs(yb - ya) < 0.3:
            return
        s = 1 if x >= x_obj else -1
        for y in (ya, yb):
            self.line("DIM", (x_obj + s * 1.0, y), (x + s * 1.5, y))
            self.line("DIM", (x - 0.9, y - 0.9), (x + 0.9, y + 0.9))
        self.line("DIM", (x, ya), (x, yb))
        if abs(yb - ya) > len(_a(label)) * h * 0.82:
            self.text((x - 0.8, (ya + yb) / 2), h, label, "center", rot=90, valign="bottom", layer="DIM")
        else:
            self.text((x + 1.5, min(ya, yb) - 3.5), h, label, "left", layer="DIM")

    def leader(self, pts, label, h=2.6, align="left"):
        """Leader line with an arrow at the first point and the label at the last."""
        self.poly("LEADER", pts)
        (x0, y0), (x1, y1) = pts[0], pts[1]
        L = math.hypot(x1 - x0, y1 - y0) or 1
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        self.tri("LEADER", (x0, y0), (x0 + 2.2 * ux - 0.6 * uy, y0 + 2.2 * uy + 0.6 * ux),
                 (x0 + 2.2 * ux + 0.6 * uy, y0 + 2.2 * uy - 0.6 * ux))
        xe, ye = pts[-1]
        lines = label.split("\n")
        for i, t in enumerate(lines):
            self.text((xe + (1.2 if align == "left" else -1.2), ye + 0.8 - i * (h + 1.2)), h, t, align)

    def level(self, x, y, label, name, left=False, w=14.0):
        """Level mark as on EPC drawings: a down-pointing triangle on the line, 'EL.+99.700' over '(FGL)'."""
        self.line("LEVEL", (x - 2, y), (x + w, y))
        self.tri("LEVEL", (x, y), (x - 1.4, y + 2.2), (x + 1.4, y + 2.2))
        tx = x + 2.5 if not left else x - 2.5
        al = "left" if not left else "right"
        self.text((tx, y + 3.2), 2.6, label, al, layer="LEVEL")
        if name:
            self.text((tx, y - 3.8), 2.4, f"({name})", al, layer="LEVEL")

    def hatch_rect(self, x0, y0, x1, y1, step=2.5, layer="HATCH"):
        """45-degree hatch clipped to a rectangle (concrete in section)."""
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        w, h = x1 - x0, y1 - y0
        c = -h
        while c < w:
            ax, ay = x0 + max(c, 0), y0 + max(-c, 0)
            bx = x0 + min(c + h, w)
            by = y0 + (bx - x0 - c)
            if bx - ax > 0.2:
                self.line(layer, (ax, ay), (bx, by))
            c += step

    def stones(self, x0, y0, x1, y1, r=1.6, layer="WMM"):
        """Rubble pattern for compacted granular fill / WMM: rows of offset circles."""
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        row, y = 0, y0 + r * 1.2
        while y < y1 - r:
            x = x0 + r * (1.2 if row % 2 == 0 else 2.5)
            while x < x1 - r:
                rr = r * (0.75 + 0.25 * ((int(x * 7 + y * 3)) % 3) / 2)
                self.circle(layer, (x, y), rr)
                x += r * 2.7
            y += r * 2.3
            row += 1

    def sand(self, x0, y0, x1, y1, step=3.0, layer="FILL"):
        """Stipple for sand fill: short dashes in staggered rows."""
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        row, y = 0, y0 + step / 2
        while y < y1:
            x = x0 + (step / 2 if row % 2 else step)
            while x < x1 - 0.3:
                self.line(layer, (x, y), (x + 0.3, y + 0.2))
                x += step * 1.6
            y += step
            row += 1

    def table(self, x, y_top, cols, rows, rh=6.0, h=2.3, head_rows=1, title=None):
        """Table with column edges cols (relative x) and rows of cell text; returns the bottom y."""
        if title:
            self.text((x + cols[-1] / 2, y_top + 2), 2.8, title, "center")
        n = len(rows)
        yb = y_top - n * rh
        self.rect("TABLE", x, yb, x + cols[-1], y_top)
        for i in range(1, n):
            self.line("TABLE", (x, y_top - i * rh), (x + cols[-1], y_top - i * rh))
        for c in cols[1:-1]:
            self.line("TABLE", (x + c, yb), (x + c, y_top))
        for i, r in enumerate(rows):
            for j, cell in enumerate(r):
                if cell in (None, ""):
                    continue
                cx = x + (cols[j] + cols[j + 1]) / 2
                self.text((cx, y_top - (i + 0.5) * rh), h * (1.05 if i < head_rows else 1.0), str(cell), "center",
                          valign="middle")
        return yb


class View:
    """A drawing view at 1:scale: metres in the design frame -> paper mm on the sheet."""

    def __init__(self, scale: float, ox: float, oy: float):
        self.s, self.ox, self.oy = scale, ox, oy

    def P(self, r, y):
        return (self.ox + r * M / self.s, self.oy + y * M / self.s)

    def L(self, m):
        return m * M / self.s


def _fit(w_m, h_m, w_mm, h_mm, scales=(5, 8, 10, 15, 20, 25, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500)):
    for sc in scales:
        if w_m * M / sc <= w_mm and h_m * M / sc <= h_mm:
            return sc
    return scales[-1]


def _mm(m):
    return f"{m * M:.0f}"


def _fmt_el(v):
    return f"{v:.3f}"


# ---------------------------------------------------------------- context

class Ctx:
    def __init__(self, inp: DesignInput, result: Optional[dict] = None):
        self.inp = inp
        self.g = geometry(inp)
        self.dr: dict[str, Any] = dict(inp.meta.drawing or {})
        self.rings = {r["name"]: r for r in self.g["rings"]}
        self.ftg = self.rings.get("footing")
        self.wall = self.rings.get("ringwall")
        self.raft = self.rings.get("raft")
        self.pcc = self.rings.get("PCC")
        self.shell = self.g.get("shell")
        self.an = self.g.get("anchors") or {}
        self.rb = self.g.get("rebar") or {}
        self.ground = self.g.get("ground") or {}
        self.im = self.ground.get("improved")
        self._result = result

    def val(self, k):
        fv = self.inp.values.get(k)
        return None if fv is None else fv.value

    def num(self, k):
        try:
            return float(self.val(k))
        except (TypeError, ValueError):
            return None

    @property
    def result(self) -> dict:
        if self._result is None:
            from ..design.run import run_design
            self._result = run_design(self.inp, explain=False)
        return self._result

    def check(self, cid):
        for c in self.result.get("checks", []):
            if c.get("check_id") == cid:
                return c
        return None

    def el(self, y_m: float) -> str:
        """Level text: elevation when the user gave the FGL elevation, else relative to FGL."""
        f = self.dr.get("fgl_el")
        try:
            return "EL." + _fmt_el(float(f) + y_m)
        except (TypeError, ValueError):
            return f"{'+' if y_m >= -0.0005 else '-'}{abs(y_m):.3f}"

    def hpp(self) -> Optional[float]:
        """HPP (high paving point) as a level relative to FGL, when both elevations were given."""
        try:
            return float(self.dr["hpp_el"]) - float(self.dr["fgl_el"])
        except (KeyError, TypeError, ValueError):
            return None


# ---------------------------------------------------------------- sheet frame and panel

def _rev(r: str) -> str:
    """Revision code for the title block: the user's code when it is short (00, A, R1), else blank."""
    r = (r or "").strip()
    head = r.split(" ")[0] if r else ""
    return head if head and len(head) <= 4 and not head.isalpha() or (head.isalpha() and len(head) <= 2) else ""


def _frame(pg: Page, cx: Ctx, title_lines: list[str], sheet_no: int, n_sheets: int) -> None:
    dr = cx.dr
    pg.rect("FRAME", 0, 0, A1W, A1H)
    pg.rect("FRAME", BORDER, BORDER, A1W - BORDER, A1H - BORDER)
    # zone grid: 16 columns, 12 rows, as on A1 EPC sheets
    for i in range(17):
        x = BORDER + (A1W - 2 * BORDER) * i / 16
        for y0, y1 in ((A1H - BORDER, A1H - 3), (BORDER, 3)):
            pg.line("FRAME", (x, y0), (x, y1))
        if i < 16:
            xm = x + (A1W - 2 * BORDER) / 32
            pg.text((xm, A1H - 6.5), 2.5, str(i + 1), "center", valign="middle", layer="FRAME")
            pg.text((xm, 6.5), 2.5, str(i + 1), "center", valign="middle", layer="FRAME")
    for i in range(13):
        y = BORDER + (A1H - 2 * BORDER) * i / 12
        pg.line("FRAME", (3, y), (BORDER, y))
        pg.line("FRAME", (A1W - BORDER, y), (A1W - 3, y))
        if i < 12:
            ym = y + (A1H - 2 * BORDER) / 24
            ch = "ABCDEFGHIJKL"[11 - i]
            pg.text((6.5, ym), 2.5, ch, "center", valign="middle", layer="FRAME")
            pg.text((A1W - 6.5, ym), 2.5, ch, "center", valign="middle", layer="FRAME")
    if dr.get("contractor"):
        pg.rect("FRAME", BORDER, A1H - BORDER - 6, BORDER + 160, A1H - BORDER)
        pg.text((BORDER + 2, A1H - BORDER - 4.3), 2.6, f"EPC CONTRACTOR:- {dr['contractor']}".upper())
    # panel
    pg.line("FRAME", (PANEL_X, BORDER), (PANEL_X, A1H - BORDER))
    _title_block(pg, cx, title_lines, sheet_no, n_sheets)


def _title_block(pg: Page, cx: Ctx, title_lines: list[str], sheet_no: int, n_sheets: int) -> None:
    dr, meta = cx.dr, cx.inp.meta
    x0, x1 = PANEL_X, A1W - BORDER
    W = x1 - x0
    y = BORDER
    # bottom row: DEPT DRAWN CHECKED APPROVED SCALE SHEET REV
    cols = [0, 30, 58, 86, 116, 142, 172, W]
    heads = ["DEPT", "DRAWN", "CHECKED", "APPROVED", "SCALE", "SHEET", "REV."]
    vals = [dr.get("dept", ""), dr.get("drawn", ""), dr.get("checked", ""), dr.get("approved", ""), "AS SHOWN",
            f"{sheet_no} OF {n_sheets}", _rev(meta.revision)]
    pg.table(x0, y + 12, cols, [heads, vals], rh=6.0, h=2.2)
    y += 12
    # drawing no.
    pg.rect("TITLE", x0, y, x1, y + 12)
    pg.text((x0 + 2, y + 9), 2.3, "DRG. NO.:")
    doc = dr.get("doc_no") or f"{meta.tank_id or 'TANK'}-FDN-DWG"
    pg.text((x0 + W / 2, y + 3.5), 3.2, doc, "center")
    y += 12
    # drawing title
    pg.rect("TITLE", x0, y, x1, y + 20)
    pg.text((x0 + 2, y + 17), 2.3, "DRAWING TITLE :")
    for i, t in enumerate(title_lines):
        pg.text((x0 + W / 2, y + 11 - i * 5), 3.0, t, "center")
    y += 20
    for key, lab in (("contractor", "CONTRACTOR :"), ("consultant", "CLIENT'S DESIGN ENGINEERING CONSULTANT :"),
                     ("client", "CLIENT :")):
        pg.rect("TITLE", x0, y, x1, y + 16)
        pg.text((x0 + 2, y + 13), 2.3, lab)
        pg.text((x0 + W / 2, y + 5), 3.6, (dr.get(key) or "-").upper(), "center")
        y += 16
    pg.rect("TITLE", x0, y, x1, y + 20)
    pg.text((x0 + 2, y + 17), 2.3, "PROJECT:")
    proj = (meta.project_name or "-").upper()
    words, lines, cur = proj.split(), [], ""
    for w_ in words:
        if len(cur) + len(w_) + 1 > 48:
            lines.append(cur)
            cur = w_
        else:
            cur = (cur + " " + w_).strip()
    lines.append(cur)
    for i, t in enumerate(lines[:3]):
        pg.text((x0 + W / 2, y + 11 - i * 4.8), 3.0, t, "center")
    y += 20
    # revision table
    rcols = [0, 14, 42, 128, 148, 168, W]
    rev = _rev(meta.revision)
    rows = [["", "", "", "", "", ""],
            [rev, dr.get("date", date.today().strftime("%d.%m.%y")), (dr.get("rev_desc") or "ISSUED FOR REVIEW").upper(),
             dr.get("drawn", ""), dr.get("checked", ""), dr.get("approved", "")],
            ["REV.", "DATE", "DESCRIPTION", "DRAWN", "CHECKED", "APPROVED"]]
    pg.table(x0, y + 18, rcols, rows, rh=6.0, h=2.2, head_rows=0)


def _panel_text(pg: Page, y: float, head: str, items: list[str], numbered=True, bullet=False, h=2.25,
                width_chars=84) -> float:
    """Heading and wrapped items in the right-hand panel; returns the y below them."""
    x = PANEL_X + 4
    pg.text((x, y), 3.0, head)
    pg.line("TEXT", (x, y - 1.2), (x + len(head) * 2.4, y - 1.2))
    y -= 6
    for i, t in enumerate(items):
        pre = f"{i + 1}." if numbered else ("-" if bullet else "")
        words, cur, first = _a(t).split(), "", True
        lines = []
        for w_ in words:
            if len(cur) + len(w_) + 1 > width_chars:
                lines.append(cur)
                cur = w_
            else:
                cur = (cur + " " + w_).strip()
        lines.append(cur)
        for ln in lines:
            if first and pre:
                pg.text((x, y), h, pre)
            pg.text((x + 6, y), h, ln)
            first = False
            y -= h + 1.5
        y -= 0.6
    return y - 3


def _keyplan_box(pg: Page, cx: Ctx) -> float:
    """Top of the panel: tank location from the coordinates the user gave (a site key plan is not available)."""
    x0, x1 = PANEL_X, A1W - BORDER
    yt, yb = A1H - BORDER, A1H - BORDER - 78
    pg.rect("TITLE", x0, yb, x1, yt)
    pg.text(((x0 + x1) / 2, yt - 7), 4.0, "KEYPLAN", "center")
    co = cx.dr.get("coordinates") or []
    if co:
        rows = [["TANK ID", "N", "E"]] + [[str(c.get("tank", "")), str(c.get("N", "")), str(c.get("E", ""))] for c in co[:6]]
        pg.table(x0 + 15, yt - 14, [0, 70, 115, 160], rows, rh=6.5, h=2.6)
        pg.text((x0 + 4, yb + 4), 2.2, "Site key plan: add from the plot plan (not part of the design data).")
    else:
        pg.text(((x0 + x1) / 2, (yt + yb) / 2 - 2), 2.6, "Add the plot-plan key plan here.", "center")
        pg.text(((x0 + x1) / 2, (yt + yb) / 2 - 8), 2.3, "Tank coordinates: enter them in Drawing details.", "center")
    return yb - 8


def _general_notes(cx: Ctx) -> list[str]:
    """Notes built from the design input; the user's own notes follow them."""
    n: list[str] = ["ALL DIMENSIONS ARE IN MM AND ALL LEVELS ARE IN METRES UNLESS NOTED OTHERWISE."]
    f = cx.dr.get("fgl_el")
    if f not in (None, ""):
        n.append(f"FINISHED GROUND LEVEL (FGL) IS TAKEN AS EL.{float(f):.3f}; ALL LEVELS ARE ELEVATIONS ON THIS DATUM.")
    else:
        n.append("LEVELS ARE RELATIVE TO FINISHED GROUND LEVEL (FGL = +0.000).")
    fck, fy = cx.num("fck"), cx.num("fy")
    if fck:
        n.append(f"GRADE OF CONCRETE SHALL BE M{fck:g}" + (f" AND REINFORCEMENT SHALL BE HIGH STRENGTH DEFORMED BARS "
                                                         f"GRADE Fe{fy:g} (IS 1786)." if fy else "."))
    pcc = cx.num("pcc_t")
    if pcc:
        n.append(f"PCC (LEAN CONCRETE) {pcc * M:.0f} MM THICK BELOW THE FOOTING.")
    cov = cx.num("cover")
    if cov:
        n.append(f"CLEAR COVER TO REINFORCEMENT {cov:g} MM UNLESS NOTED OTHERWISE.")
    sbc, df = cx.num("sbc_net"), cx.num("Df")
    basis = str(cx.val("sbc_basis") or "")
    if sbc:
        n.append(f"NET ALLOWABLE BEARING CAPACITY USED IN DESIGN {sbc:g} kN/m2" + (f" AT {df:g} M BELOW FGL" if df else "")
                 + (" ON IMPROVED GROUND." if basis == "improved" else "."))
    if cx.im:
        r_ftg = max(r["r_out"] for r in cx.g["rings"] if r["kind"] == "concrete")
        n.append(f"GROUND BELOW THE FOUNDATION SHALL BE IMPROVED/REPLACED OVER %%c{_mm(2 * cx.im['r'])} "
                 f"({_mm(cx.im['r'] - r_ftg)} MM BEYOND THE OUTER EDGE OF THE FOOTING) TO "
                 f"{_mm(cx.im['y1'] - cx.im['y0'])} MM BELOW FOUNDING LEVEL, IN COMPACTED LAYERS; THE NET BEARING "
                 f"CAPACITY OF {cx.im['sbc_net']:g} kN/m2 SHALL BE PROVEN BY PLATE LOAD TESTS (IS 1888).")
    if cx.an.get("n"):
        n.append(f"{cx.an['n']} NOS. M{cx.an['dia'] * M:.0f} ANCHOR BOLTS ON %%c{_mm(2 * cx.an['radius'])} BOLT CIRCLE. "
                 "PROJECTION, CHAIRS AND NUTS AS PER THE TANK VENDOR'S DRAWING.")
    if cx.dr.get("slope"):
        n.append(f"TANK PAD TOP SHALL SLOPE {cx.dr['slope']} DOWNWARDS FROM THE TANK CENTRE TOWARDS THE SHELL.")
    n += [str(t).upper() for t in (cx.dr.get("notes") or []) if str(t).strip()]
    return n


LEGENDS = ["T.O.C - TOP OF CONCRETE", "B.O.F - BOTTOM OF FOOTING", "F.G.L - FINISHED GROUND LEVEL",
           "H.P.P - HIGH PAVING POINT", "EL. - ELEVATION", "THK - THICKNESS", "C/C - CENTRE TO CENTRE",
           "%%c - DIAMETER", "T / B - TOP / BOTTOM"]


# ---------------------------------------------------------------- sheet 1: foundation plan

def _plan_view(pg: Page, cx: Ctx) -> None:
    rmax = max([r["r_out"] for r in cx.g["rings"]] + [cx.im["r"] if cx.im else 0])
    sc = _fit(2 * rmax + 2, 2 * rmax + 2, 420, 380, (50, 75, 100, 125, 150, 200, 250, 300))
    v = View(sc, 293, 372)
    c = v.P(0, 0)
    wall, ftg = cx.wall, cx.ftg
    # concrete rings
    for r in cx.g["rings"]:
        if r["kind"] == "concrete":
            for rad in (r["r_in"], r["r_out"]):
                if rad > 1e-3:
                    pg.circle("CONCRETE", c, v.L(rad))
    if cx.pcc:
        pg.circle("PCC", c, v.L(cx.pcc["r_out"]))
    # hatch the ringwall band (radial strokes) like the ringwall in plan on EPC drawings
    band = wall or ftg
    if band:
        for k in range(0, 360, 2):
            a = math.radians(k + 1)
            r0, r1 = v.L(band["r_in"]), v.L(band["r_out"])
            pg.line("HATCH", (c[0] + r0 * math.cos(a), c[1] + r0 * math.sin(a)),
                    (c[0] + r1 * math.cos(a + 0.012), c[1] + r1 * math.sin(a + 0.012)))
    if cx.shell:
        pg.circle("TANK", c, v.L(cx.shell["r"]))
    if cx.im:
        pg.circle("IMPROVED", c, v.L(cx.im["r"]))
    # ring drain
    rd = cx.dr.get("ring_drain_w")
    if rd not in (None, "") and ftg:
        try:
            w = float(rd)
            pg.circle("DRAIN", c, v.L(ftg["r_out"] + 0.3))
            pg.circle("DRAIN", c, v.L(ftg["r_out"] + 0.3 + w))
        except ValueError:
            pass
    # leak detection pipes
    lp = cx.dr.get("leak_pipes_deg")
    if lp not in (None, "") and wall:
        try:
            step = float(lp)
            k = step / 2
            while k < 360:
                a = math.radians(k)
                pg.line("HIDDEN", c, (c[0] + v.L(wall["r_out"]) * math.cos(a), c[1] + v.L(wall["r_out"]) * math.sin(a)))
                k += step
            a = math.radians(step / 2 + step)
            p0 = (c[0] + v.L(wall["r_in"] * 0.85) * math.cos(a), c[1] + v.L(wall["r_in"] * 0.85) * math.sin(a))
            pg.leader([p0, (p0[0] + 40, p0[1] + 28), (p0[0] + 48, p0[1] + 28)],
                      f"PERFORATED LEAK DETECTION PIPES\nEVERY {step:g}%%d (SEE NOTES)")
        except ValueError:
            pass
    # centre lines, angle labels and level marks
    R = v.L(rmax) + 14
    hpp = cx.hpp()
    for ang, (dx, dy) in ((0, (0, 1)), (90, (1, 0)), (180, (0, -1)), (270, (-1, 0))):
        end = (c[0] + dx * R, c[1] + dy * R)
        pg.line("CENTRE", c, end)
        lab = f"{ang}%%d"
        if dy:
            pg.text((end[0] - 2, end[1] + (3 if dy > 0 else -6)), 3.0, lab, "right")
            pg.text((end[0] + 2, end[1] + (3 if dy > 0 else -6)), 2.6, "CL OF TANK", "left")
            if hpp is not None:
                pg.level(end[0] + 2, end[1] + (-4 if dy > 0 else -14), cx.el(hpp), "H.P.P LVL")
        else:
            pg.text((end[0] + (2 if dx > 0 else -2), end[1] + 3), 3.0, lab, "left" if dx > 0 else "right")
            pg.text((end[0] + (2 if dx > 0 else -2), end[1] - 4), 2.6, "CL OF TANK", "left" if dx > 0 else "right")
            if hpp is not None:
                pg.level(end[0] + (2 if dx > 0 else -16), end[1] - 12, cx.el(hpp), "H.P.P LVL")
            # section mark 1-1
            sx = end[0] - dx * 8
            pg.tri("TEXT", (sx, end[1] + 5), (sx - 3 * dx, end[1] + 5), (sx, end[1] + 9))
            pg.text((sx + dx * 2.5, end[1] + 5.5), 4.0, "1", "center")
    pg.circle("CENTRE", c, 1.0)
    # bottom slope arrows
    if cx.dr.get("slope") and wall:
        for k in (45, 135, 225, 315):
            a = math.radians(k)
            rm = v.L(wall["r_in"]) * 0.55
            p = (c[0] + rm * math.cos(a), c[1] + rm * math.sin(a))
            rot = k - 90 if k in (45, 135) else k + 90
            rot = (k + 90) % 180 if True else rot
            pg.text(p, 3.0, f"SLOPE {cx.dr['slope']} (TYP.)", "center", rot=(k - 90) if k < 180 else (k - 270),
                    valign="middle")
    # dimensions: right column (ringwall ID / OD), bottom rows (footing ID, C/C, footing OD)
    if wall:
        xr = c[0] + v.L(rmax) + 46
        for i, (rad, lab) in enumerate(((wall["r_in"], "RING WALL ID"), (wall["r_out"], "RING WALL OD"))):
            pg.dim_v(xr + i * 9, c[1] - v.L(rad), c[1] + v.L(rad), c[0] + v.L(rad) * 0.2, f"{_mm(2 * rad)} {lab}")
    rows = []
    if ftg:
        rows.append((ftg["r_in"], "FOOTING ID"))
    if wall:
        rows.append(((wall["r_in"] + wall["r_out"]) / 2, "C/C RING WALL"))
    if ftg:
        rows.append((ftg["r_out"], "FOOTING OD"))
    if cx.raft:
        rows.append((cx.raft["r_out"], "RAFT DIA"))
    yb = c[1] - v.L(rmax) - 42
    for i, (rad, lab) in enumerate(rows):
        pg.dim_h(c[0] - v.L(rad), c[0] + v.L(rad), c[1] - v.L(rad) * 0.3, yb - i * 9, f"{_mm(2 * rad)} {lab}")
    # callouts for thickness and widths, at 225 degrees
    if wall:
        a = math.radians(222)
        p = (c[0] + v.L((wall["r_in"] + wall["r_out"]) / 2) * math.cos(a), c[1] + v.L((wall["r_in"] + wall["r_out"]) / 2) * math.sin(a))
        pg.leader([p, (p[0] - 30, p[1] + 22), (p[0] - 34, p[1] + 22)],
                  f"{_mm(wall['r_out'] - wall['r_in'])} THK RING WALL", align="right")
    if ftg:
        a = math.radians(232)
        p = (c[0] + v.L(ftg["r_out"] - 0.1) * math.cos(a), c[1] + v.L(ftg["r_out"] - 0.1) * math.sin(a))
        pg.leader([p, (p[0] - 26, p[1] - 4), (p[0] - 30, p[1] - 4)],
                  f"FOOTING {_mm(ftg['r_out'] - ftg['r_in'])} WIDE x {_mm(ftg['y1'] - ftg['y0'])} THK", align="right")
    if cx.im:
        a = math.radians(300)
        p = (c[0] + v.L(cx.im["r"]) * math.cos(a), c[1] + v.L(cx.im["r"]) * math.sin(a))
        pg.leader([p, (p[0] + 22, p[1] - 10), (p[0] + 26, p[1] - 10)],
                  f"LIMIT OF IMPROVED GROUND\n%%c{_mm(2 * cx.im['r'])}")
    pg.title(c[0], yb - len(rows) * 9 - 6, "FOUNDATION PLAN", f"(SCALE 1:{sc})", h=7.0)
    _north(pg, 40, A1H - 45)


def _north(pg: Page, x, y):
    pg.circle("TEXT", (x, y), 6)
    pg.tri("TEXT", (x, y + 14), (x - 2.5, y + 6.5), (x + 2.5, y + 6.5))
    pg.line("TEXT", (x, y - 12), (x, y - 6))
    pg.line("TEXT", (x - 12, y), (x - 6, y))
    pg.line("TEXT", (x + 6, y), (x + 12, y))
    pg.text((x, y), 4.5, "N", "center", valign="middle")
    pg.text((x, y + 15), 2.6, "PLANT NORTH", "center")


def _settlement_tables(pg: Page, cx: Ctx, x: float, y_top: float) -> None:
    from ..design.run import Acc, settlement
    try:
        s = settlement(Acc(cx.inp, {}))
    except Exception:
        s = None
    if s:
        g_s = cx.num("gamma_soil") or 0.0
        Dfl = s["Df_load"]
        A = math.pi / 4 * s["D_load"] ** 2
        qn_op = s["q_net"]
        rows = [["LOAD %", "CENTRE", "EDGE", "DIFF.", "CENTRE", "EDGE", "DIFF."]]
        cases = []
        for key in ("hydrotest_t", "operating_t"):
            t = cx.num(key)
            cases.append(None if t is None else (t * 9.80665 / A - g_s * Dfl))
        for pct in (100, 75, 50, 25):
            row = [str(pct)]
            for qn in cases:
                if qn is None or qn_op <= 0:
                    row += ["-", "-", "-"]
                    continue
                f = max(pct / 100 * (qn + g_s * Dfl) - g_s * Dfl, 0) / qn_op
                ic, ie = s["imm_c"] * f, s["imm_e"] * f
                row += [f"{ic:.1f}", f"{ie:.1f}", f"{ic - ie:.1f}"]
            rows.append(row)
        cols = [0, 18, 38, 58, 78, 98, 118, 138]
        pg.text((x + 69, y_top + 9), 2.8, "IMMEDIATE SETTLEMENT (Si) FOR TANK FOUNDATION (mm)", "center")
        pg.table(x, y_top + 6, [0, 18, 78, 138], [["", "Si DUE TO HYDROTEST LOAD", "Si DUE TO OPERATING LOAD"]], rh=6, h=2.2)
        yb = pg.table(x, y_top, cols, rows, rh=5.5, h=2.2)
        pg.text((x, yb - 4), 2.0, f"Elastic settlement, {s['imm_method']}; scales with net pressure.")
        y_top = yb - 14
    rows = [["DESCRIPTION", "FORMULA", "VALUE", "LIMIT", "CHECK"]]
    for cid, lab, f in (("SET-CENTRE", "MAXIMUM SETTLEMENT AT TANK CENTRE", "Si + Sc"),
                        ("SET-EDGE", "MAXIMUM SETTLEMENT AT SHELL EDGE", "Si + Sc"),
                        ("SET-DIFF", "MAXIMUM DIFFERENTIAL SETTLEMENT", "centre - edge")):
        c = cx.check(cid)
        if not c:
            continue
        dmd, cap = c.get("demand"), c.get("capacity")
        rows.append([lab, f, "-" if dmd is None else f"{dmd:.1f} MM", "-" if cap is None else f"{cap:.0f} MM",
                     c.get("status", "")])
    pg.text((x + 75, y_top + 3), 2.8, "LONG-TERM SETTLEMENT (S) FOR TANK FOUNDATION", "center")
    pg.table(x, y_top, [0, 62, 84, 104, 124, 150], rows, rh=5.5, h=2.1)


def _boq(pg: Page, cx: Ctx, x: float, y_top: float) -> None:
    q = cx.result.get("quantities") or {}
    lines = {l["item"]: l for l in q.get("lines", [])}
    try:
        n_t = int(float(cx.dr.get("n_tanks") or 1))
    except ValueError:
        n_t = 1
    fck = cx.num("fck")
    rows = [["ITEM", "BILL OF QUANTITIES", "QTY FOR 1 TANK", f"QTY FOR {n_t} TANKS", "UNIT"]]
    k = 1
    for key, lab in (("RCC total", f"M{fck:g} CONCRETE" if fck else "RCC"), ("PCC below footing", "PCC")):
        if key in lines:
            v = lines[key]["quantity"]
            rows.append([f"{k}.", lab, f"{v:,.1f}", f"{v * n_t:,.1f}", "CUM"])
            k += 1
    bars = sorted([(int(it.split("T")[-1]), l) for it, l in lines.items() if it.startswith("Reinforcement T")])
    if bars:
        rows.append(["", "REINFORCEMENT (EXCLUDING WASTAGE)", "", "", ""])
        for i, (dmm, l) in enumerate(bars, 1):
            rows.append([f"{i}.", f"T{dmm}", f"{l['quantity']:.2f}", f"{l['quantity'] * n_t:.2f}", "MT"])
    for key, lab in (("Excavation", "EXCAVATION"), ("Backfill to FGL", "BACKFILL TO FGL")):
        if key in lines:
            v = lines[key]["quantity"]
            rows.append([f"{k}.", lab, f"{v:,.0f}", f"{v * n_t:,.0f}", "CUM"])
            k += 1
    yb = pg.table(x, y_top, [0, 12, 64, 96, 128, 146], rows, rh=5.5, h=2.1)
    pg.text((x, yb - 4), 2.0, "Quantities from the design dimensions; laps and wastage not included.")


def sheet1(d: Dxf, x0: float, cx: Ctx, n_sheets: int) -> None:
    pg = Page(d, x0)
    tank = cx.inp.meta.tank_id or ""
    dia = cx.num("D")
    _frame(pg, cx, ["FOUNDATION DETAIL DRAWING FOR STORAGE TANK", f"{tank}" + (f" ({dia:g}M DIA)" if dia else ""),
                    "FOUNDATION PLAN"], 1, n_sheets)
    y = _keyplan_box(pg, cx)
    y = _panel_text(pg, y, "NOTES: -", _general_notes(cx))
    refs = [str(r) for r in (cx.dr.get("reference_drawings") or []) if str(r).strip()]
    if refs:
        _panel_text(pg, y, "REFERENCE DRAWINGS: -", refs)
    _plan_view(pg, cx)
    co = cx.dr.get("coordinates") or []
    if co:
        rows = [["TANK ID", "N", "E"]] + [[str(c.get("tank", "")), str(c.get("N", "")), str(c.get("E", ""))] for c in co[:5]]
        pg.text((20, 104), 4.0, "TANK COORDINATES TABLE-1")
        pg.table(20, 100, [0, 70, 110, 150], rows, rh=8, h=3.0)
    _settlement_tables(pg, cx, 196, 100)
    _boq(pg, cx, 490, 100)


# ---------------------------------------------------------------- sheet 2: anchor bolts

def _anchor_plan(pg: Page, cx: Ctx) -> None:
    an, wall = cx.an, cx.wall
    R = an["radius"]
    rmax = (wall or cx.raft or {"r_out": R + 0.5})["r_out"]
    sc = _fit(2 * rmax + 6, 2 * rmax + 6, 400, 420, (50, 75, 100, 125, 150, 200, 250))
    v = View(sc, 245, 330)
    c = v.P(0, 0)
    if wall:
        pg.circle("CONCRETE", c, v.L(wall["r_in"]))
        pg.circle("CONCRETE", c, v.L(wall["r_out"]))
    elif cx.raft:
        pg.circle("CONCRETE", c, v.L(cx.raft["r_out"]))
    pg.circle("CENTRE", c, v.L(R))
    for x, y in an["positions"]:
        p = (c[0] + v.L(x), c[1] + v.L(y))
        a = math.atan2(y, x)
        pg.line("ANCHOR", (p[0] - 2.2 * math.cos(a), p[1] - 2.2 * math.sin(a)), (p[0] + 2.2 * math.cos(a), p[1] + 2.2 * math.sin(a)))
        pg.circle("ANCHOR", p, 0.9)
    E = v.L(rmax) + 14
    for ang, (dx, dy) in ((0, (0, 1)), (90, (1, 0)), (180, (0, -1)), (270, (-1, 0))):
        end = (c[0] + dx * E, c[1] + dy * E)
        pg.line("CENTRE", (c[0] - dx * E, c[1] - dy * E), end)
        al = "left" if dx >= 0 else "right"
        off = (2 if dx >= 0 else -2)
        pg.text((end[0] + off, end[1] + (3 if dy >= 0 else -6)), 3.2, f"{ang}%%d", al)
        pg.text((end[0] + off, end[1] + (-3 if dy == 0 else (8 if dy > 0 else -11))), 2.6, "CL OF TANK", al)
    pg.circle("CENTRE", c, 1.2)
    # angular spacing of the first bolts either side of 0 degrees (bolts measured from the 0-degree axis)
    n = an["n"]
    pitch = 360.0 / n
    pos = an["positions"]
    angs = [(math.degrees(math.atan2(y, x)) % 360) for x, y in pos]
    rr = v.L(R) + 9
    # 0 degrees on the drawing is up; the design frame measures from +x. Rotate labels to sit near the top.
    first = min(angs, key=lambda t: abs(((90 - t) + 180) % 360 - 180))
    for k in range(-2, 2):
        a0 = math.radians(first + k * pitch)
        a1 = math.radians(first + (k + 1) * pitch)
        p0 = (c[0] + rr * math.cos(a0), c[1] + rr * math.sin(a0))
        p1 = (c[0] + rr * math.cos(a1), c[1] + rr * math.sin(a1))
        pg.line("DIM", (c[0] + (rr - 6) * math.cos(a0), c[1] + (rr - 6) * math.sin(a0)), (p0[0], p0[1]))
        pg.line("DIM", p0, p1)
        am = (a0 + a1) / 2
        pg.text((c[0] + (rr + 3) * math.cos(am), c[1] + (rr + 3) * math.sin(am)), 2.6, f"{pitch:.3f}%%d".replace(".000", ""),
                "center", rot=math.degrees(am) - 90, valign="bottom")
    # BCD
    a = math.radians(-25)
    pa = (c[0] - v.L(R) * math.cos(a), c[1] - v.L(R) * math.sin(a))
    pb = (c[0] + v.L(R) * math.cos(a), c[1] + v.L(R) * math.sin(a))
    pg.line("DIM", pa, pb)
    for p in (pa, pb):
        pg.line("DIM", (p[0] - 1, p[1] - 1), (p[0] + 1, p[1] + 1))
    pg.text((pb[0] + 3, pb[1] - 2), 3.2, f"%%c{_mm(2 * R)} (BCD)", "left", rot=-25)
    # callout
    p = (c[0] + v.L(R) * math.cos(math.radians(60)), c[1] + v.L(R) * math.sin(math.radians(60)))
    grade = cx.val("anchor_grade") or ""
    pg.leader([p, (p[0] + 50, p[1] + 40), (p[0] + 56, p[1] + 40)],
              f"{n} - M{an['dia'] * M:.0f} ANCHOR BOLTS" + (f" ({grade})" if grade else "") +
              f"\nEMBEDMENT {_mm(an['y_top'] - an['y_bottom'] - 0.3 if False else (cx.wall or cx.raft)['y1'] - an['y_bottom'])} MM")
    if wall:
        pg.dim_h(c[0] - v.L(wall["r_out"]), c[0] + v.L(wall["r_out"]), c[1], c[1] - E + 4,
                 f"{_mm(2 * wall['r_out'])}")
    pg.title(c[0], 62, "ANCHOR BOLT PLAN", f"(SCALE 1:{sc})", h=7.0)


def _anchor_detail(pg: Page, cx: Ctx) -> None:
    an = cx.an
    w = cx.wall or cx.raft
    top = w["y1"]
    r_in = cx.wall["r_in"] if cx.wall else an["radius"] - 0.4
    r_out = w["r_out"]
    proj = 0.30       # display only: the projection is the vendor's
    h_m = top + proj - (an["y_bottom"] - 0.25)
    sc = _fit(r_out - r_in + 0.8, h_m + 0.3, 150, 330, (5, 8, 10, 15, 20, 25))
    cxm = (r_in + r_out) / 2
    v = View(sc, 548 - cxm * M / sc, 90 - (an["y_bottom"] - 0.25) * M / sc)
    yb = an["y_bottom"] - 0.25
    x0, y0 = v.P(r_in, yb)
    x1, y1 = v.P(r_out, top)
    pg.line("CONCRETE", (x0, y1), (x1, y1))
    pg.line("CONCRETE", (x0, y0), (x0, y1))
    pg.line("CONCRETE", (x1, y0), (x1, y1))
    zz = [(x0, y0)] + [(x0 + (x1 - x0) * i / 10, y0 + (1.5 if i % 2 else 0)) for i in range(1, 11)]
    pg.poly("FRAME", zz)
    pg.sand(x0, y0 + 2, x1, y1, step=3.2, layer="HATCH")
    xb, yb_ = v.P(an["radius"], an["y_bottom"])
    dd = max(v.L(an["dia"]) / 2, 0.8)
    ytop = v.P(0, top + proj)[1]
    pg.line("ANCHOR", (xb - dd, yb_), (xb - dd, ytop))
    pg.line("ANCHOR", (xb + dd, yb_), (xb + dd, ytop))
    pg.line("CENTRE", (xb, yb_ - 8), (xb, ytop + 8))
    pl = v.L(an.get("plate") or 0.1) / 2
    pg.solid("ANCHOR", xb - pl, yb_ - max(v.L(0.02), 1.0), xb + pl, yb_)
    # nuts/base plate shown dashed (vendor)
    pg.rect("HIDDEN", xb - 10, y1, xb + 10, y1 + max(v.L(0.03), 1.5))
    pg.text((xb + 12, y1 + 2), 2.4, "BASE PL. / CHAIR (VENDOR)")
    if cx.shell:
        xs = v.P(cx.shell["r"], 0)[0]
        pg.rect("TANK", xs - 0.6, y1, xs + 0.6, ytop + 6)
        pg.text((xs - 2, ytop + 8), 2.4, "TANK SHELL", "right")
    # dimensions
    if cx.shell and cx.wall and r_in < cx.shell["r"] < an["radius"]:
        xs = v.P(cx.shell["r"], 0)[0]
        pg.dim_h(x0, xs, y1, y1 + 16, _mm(cx.shell["r"] - r_in))
        pg.dim_h(xs, xb, y1, y1 + 16, _mm(an["radius"] - cx.shell["r"]))
    elif cx.wall:
        pg.dim_h(x0, xb, y1, y1 + 16, _mm(an["radius"] - r_in))
    pg.dim_h(xb, x1, y1, y1 + 16, _mm(r_out - an["radius"]))
    pg.dim_h(x0, x1, y1, y1 + 25, _mm(r_out - r_in))
    pg.dim_v(x1 + 12, yb_, y1, x1, _mm(top - an["y_bottom"]))
    pg.dim_h(xb - pl, xb + pl, yb_ - 1, yb_ - 10, f"{_mm(2 * (an.get('plate') or 0.1) / 2)} SQ")
    pg.leader([(xb + pl, yb_ - 0.5), (xb + pl + 20, yb_ + 10), (xb + pl + 24, yb_ + 10)],
              f"{(an.get('plate') or 0.1) * M:.0f}x{(an.get('plate') or 0.1) * M:.0f} HEAD PLATE")
    pg.leader([(xb + dd, (yb_ + y1) / 2), (xb + 28, (yb_ + y1) / 2 + 12), (xb + 32, (yb_ + y1) / 2 + 12)],
              f"M{an['dia'] * M:.0f} ANCHOR BOLT")
    pg.text(((x0 + x1) / 2, y0 - 10), 2.4, "Projection above concrete, sleeve, chair and nuts:", "center")
    pg.text(((x0 + x1) / 2, y0 - 14), 2.4, "as per the tank vendor's anchor bolt standard.", "center")
    pg.title((x0 + x1) / 2, y0 - 26, f"{an['n']}-NOS M{an['dia'] * M:.0f} ANCHOR BOLT DETAIL", f"(SCALE 1:{sc})", h=5.0)


def sheet2(d: Dxf, x0: float, cx: Ctx, n_sheets: int) -> None:
    pg = Page(d, x0)
    tank = cx.inp.meta.tank_id or ""
    _frame(pg, cx, ["FOUNDATION DETAIL DRAWING FOR STORAGE TANK", tank, "ANCHOR BOLT PLAN AND DETAIL"], 2, n_sheets)
    y = _keyplan_box(pg, cx)
    y = _panel_text(pg, y, "NOTES: -", ["ALL DIMENSIONS ARE IN MM AND ALL LEVELS ARE IN METRES UNLESS NOTED OTHERWISE.",
                                       "REFER GENERAL NOTES ON SHEET 1."])
    y = _panel_text(pg, y, "LEGENDS: -", LEGENDS, numbered=False)
    cov = cx.num("cover")
    if cov:
        _panel_text(pg, y, "CLEAR COVERS:", [f"FOUNDATION AND RINGWALL - {cov:g} MM"], numbered=False, bullet=True)
    if cx.an.get("n"):
        _anchor_plan(pg, cx)
        _anchor_detail(pg, cx)
    else:
        pg.text((320, 300), 5.0, "NO ANCHOR BOLTS IN THIS DESIGN", "center")


# ---------------------------------------------------------------- sheet 3: sections and details

def _section_11(pg: Page, cx: Ctx) -> None:
    rings = cx.g["rings"]
    edge = max(r["r_out"] for r in rings)
    half = max(edge, cx.im["r"] if cx.im else 0) + 1.5
    y_low = min([r["y0"] for r in rings] + [cx.im["y0"] if cx.im else 0]) - 0.3
    top_c = max(r["y1"] for r in rings)
    sc = _fit(2 * half, top_c + 2.0 - y_low, 560, 130, (100, 125, 150, 200, 250, 300))
    v = View(sc, 320, 0)
    v.oy = 445 - y_low * M / sc
    P = v.P
    # ground line and improved zone
    pg.line("SOIL", P(-half, 0), P(half, 0))
    if cx.im:
        a, b = P(-cx.im["r"], cx.im["y0"]), P(cx.im["r"], cx.im["y1"])
        pg.rect("IMPROVED", a[0], a[1], b[0], b[1])
        pg.stones(a[0], a[1], b[0], b[1], r=1.4)
        pg.dim_v(a[0] - 8, a[1], b[1], a[0], _mm(cx.im["y1"] - cx.im["y0"]))
        r_ftg = max(r["r_out"] for r in rings if r["kind"] == "concrete")
        pg.dim_h(P(-r_ftg, 0)[0], a[0], b[1], b[1] + 3, _mm(cx.im["r"] - r_ftg))
    # concrete
    for r in rings:
        for s_ in (-1, 1):
            lo, hi = sorted((s_ * r["r_in"], s_ * r["r_out"]))
            if hi - lo < 1e-4:
                continue
            p0, p1 = P(lo, r["y0"]), P(hi, r["y1"])
            lay = {"concrete": "CONCRETE", "pcc": "PCC"}.get(r["kind"], "FILL")
            pg.rect(lay, p0[0], p0[1], p1[0], p1[1])
            if r["kind"] == "concrete":
                pg.hatch_rect(p0[0], p0[1], p1[0], p1[1], step=1.4)
            if r["kind"] in ("concrete", "pcc") and r["r_in"] < 1e-6:
                break
    # tank pad and bottom plate
    pad = cx.g.get("pad")
    if pad:
        p0, p1 = P(-pad["r_out"], pad["y0"]), P(pad["r_out"], pad["y1"])
        pg.sand(p0[0], p0[1], p1[0], p1[1], step=2.6)
        pg.line("TANK", P(-pad["r_out"], pad["y1"]), P(pad["r_out"], pad["y1"]))
        pg.leader([P(-pad["r_out"] * 0.55, (pad["y0"] + pad["y1"]) / 2), (P(-pad["r_out"] * 0.55, 0)[0] - 5, P(0, top_c + 2.6)[1]),
                   (P(-pad["r_out"] * 0.55, 0)[0], P(0, top_c + 2.6)[1])], "TANK PAD FILL (COMPACTED)")
        if cx.dr.get("slope"):
            for s_ in (-1, 1):
                x = P(s_ * pad["r_out"] * 0.35, 0)[0]
                y = P(0, pad["y1"])[1] + 6
                pg.text((x, y), 3.0, f"SLOPE {cx.dr['slope']}", "center")
                pg.line("LEADER", (x - s_ * 8, y - 2), (x + s_ * 14, y - 2))
                pg.tri("LEADER", (x + s_ * 16, y - 2), (x + s_ * 13, y - 1), (x + s_ * 13, y - 3))
    # tank outline (stub) and centre line
    if cx.shell:
        R = cx.shell["r"]
        yt = top_c + 1.6
        for s_ in (-1, 1):
            pg.line("TANK", P(s_ * R, top_c), P(s_ * R, yt))
        pts = [P(-R, yt)]
        for i in range(1, 20):
            x = -R + 2 * R * i / 20
            pts.append(P(x, yt + 0.25 * math.sin(math.pi * i / 20) * (1 if i % 2 else 0.9)))
        pts.append(P(R, yt))
        pg.poly("TANK", pts)
    pg.line("CENTRE", P(0, y_low - 0.2), P(0, top_c + 2.2))
    pg.text((P(0, 0)[0] + 2, P(0, top_c + 2.0)[1]), 2.6, "CL OF TANK FOUNDATION")
    # dimensions under the section
    yb = P(0, y_low)[1] - 6
    rows = []
    if cx.ftg:
        rows.append((cx.ftg["r_in"], "FOOTING ID"))
    if cx.wall:
        rows.append(((cx.wall["r_in"] + cx.wall["r_out"]) / 2, "C/C RING WALL"))
    if cx.ftg:
        rows.append((cx.ftg["r_out"], "FOOTING OD"))
    if cx.raft:
        rows.append((cx.raft["r_out"], "RAFT DIA"))
    for i, (rad, lab) in enumerate(rows):
        pg.dim_h(P(-rad, 0)[0], P(rad, 0)[0], P(0, y_low + 0.3)[1], yb - i * 8, f"{_mm(2 * rad)} {lab}")
    # levels at the right
    xr = P(half, 0)[0] + 4
    marks = [(top_c, "T.O.C"), (0.0, "FGL")]
    hpp = cx.hpp()
    if hpp is not None:
        marks.append((hpp, "HPP"))
    if cx.ftg or cx.raft:
        marks.append((min(r["y0"] for r in rings if r["kind"] == "concrete"), "B.O.F"))
    xl = P(-half, 0)[0] - 4
    for lv, nm in marks:
        if nm == "B.O.F":
            pg.level(xl, P(0, lv)[1], cx.el(lv), nm, left=True)
        else:
            pg.level(xr if nm != "HPP" else xr + 22, P(0, lv)[1], cx.el(lv), nm)
    # detail call-outs
    if cx.wall:
        p = P(-cx.wall["r_out"], top_c)
        pg.circle("TEXT", p, 6)
        pg.text((p[0] - 7, p[1] + 7), 2.6, "DETAIL-A", "right")
    pg.title(320, P(0, y_low)[1] - 6 - len(rows) * 8 - 8, "SECTION 1-1", f"(SCALE 1:{sc})", h=6.0)


def _detail_a(pg: Page, cx: Ctx) -> None:
    wall, ftg, pcc = cx.wall, cx.ftg, cx.pcc
    if not wall:
        return
    rb, an = cx.rb, cx.an
    r_a = (ftg or wall)["r_in"] - 0.15
    r_b = (ftg or wall)["r_out"] + 0.15
    y_a = (pcc["y0"] if pcc else (ftg or wall)["y0"]) - 0.05
    y_b = wall["y1"] + 0.35
    sc = _fit(r_b - r_a, y_b - y_a, 260, 325, (5, 8, 10, 15, 20, 25))
    v = View(sc, 0, 0)
    v.ox = 210 - (r_a + r_b) / 2 * M / sc
    v.oy = 48 - y_a * M / sc
    P = v.P
    # outline: footing + wall (inverted T), PCC, soil over outer projection
    pts = []
    if ftg:
        pts = [P(ftg["r_in"], ftg["y0"]), P(ftg["r_out"], ftg["y0"]), P(ftg["r_out"], ftg["y1"]),
               P(wall["r_out"], ftg["y1"]), P(wall["r_out"], wall["y1"]), P(wall["r_in"], wall["y1"]),
               P(wall["r_in"], ftg["y1"]), P(ftg["r_in"], ftg["y1"])]
    else:
        pts = [P(wall["r_in"], wall["y0"]), P(wall["r_out"], wall["y0"]), P(wall["r_out"], wall["y1"]), P(wall["r_in"], wall["y1"])]
    pg.poly("CONCRETE", pts, closed=True)
    if pcc:
        a, b = P(pcc["r_in"], pcc["y0"]), P(pcc["r_out"], pcc["y1"])
        pg.rect("PCC", a[0], a[1], b[0], b[1])
        pg.leader([(b[0] - 3, (a[1] + b[1]) / 2), (b[0] + 12, a[1] - 8), (b[0] + 16, a[1] - 8)],
                  f"{_mm(pcc['y1'] - pcc['y0'])} THK. LEAN CONCRETE (PCC)")
    # ground line and soil hatch outside
    g0 = P(r_a, 0)
    pg.line("SOIL", P(wall["r_out"], 0), (P(r_b, 0)[0] + 25, g0[1]))
    for k in range(4):
        x = P(r_b, 0)[0] + 4 + k * 5
        pg.line("SOIL", (x, g0[1]), (x - 3, g0[1] - 3))
    # tank shell, bottom plate and pad
    top = wall["y1"]
    if cx.shell:
        xs = P(cx.shell["r"], 0)[0]
        pg.rect("TANK", xs - 0.8, P(0, top)[1], xs + 0.8, P(0, y_b)[1] + 6)
        pg.leader([(xs + 0.8, P(0, y_b)[1]), (xs + 22, P(0, y_b)[1] + 6), (xs + 26, P(0, y_b)[1] + 6)], "TANK SHELL PLT.")
        bp = cx.g.get("bottom_plate")
        if bp:
            pg.line("TANK", P(wall["r_in"] - 0.25, top + 0.006), (xs + 1, P(0, top + 0.006)[1]))
            pg.text((P(wall["r_in"] - 0.25, 0)[0], P(0, top)[1] + 1.5), 2.2, "TANK BOTTOM PLT.", "right")
    # dimensions
    yt = P(0, top)[1]
    pg.dim_h(P(wall["r_in"], 0)[0], P(wall["r_out"], 0)[0], yt, yt + 16, _mm(wall["r_out"] - wall["r_in"]))
    if an.get("n") and an["radius"] < wall["r_out"]:
        xb = P(an["radius"], 0)[0]
        pg.dim_h(P(wall["r_in"], 0)[0], xb, yt, yt + 8, _mm(an["radius"] - wall["r_in"]))
        pg.dim_h(xb, P(wall["r_out"], 0)[0], yt, yt + 8, _mm(wall["r_out"] - an["radius"]))
    if ftg:
        yf = P(0, ftg["y0"])[1]
        yd = (P(0, pcc["y0"])[1] if pcc else yf) - 8
        pg.dim_h(P(ftg["r_in"], 0)[0], P(ftg["r_out"], 0)[0], yf, yd - 8, _mm(ftg["r_out"] - ftg["r_in"]))
        pg.dim_h(P(ftg["r_in"], 0)[0], P(wall["r_in"], 0)[0], yf, yd, _mm(wall["r_in"] - ftg["r_in"]))
        pg.dim_h(P(wall["r_out"], 0)[0], P(ftg["r_out"], 0)[0], yf, yd, _mm(ftg["r_out"] - wall["r_out"]))
        xl = P(ftg["r_in"], 0)[0]
        pg.dim_v(xl - 8, P(0, ftg["y0"])[1], P(0, ftg["y1"])[1], xl, _mm(ftg["y1"] - ftg["y0"]))
        pg.dim_v(xl - 8, P(0, ftg["y1"])[1], yt, P(wall["r_in"], 0)[0], _mm(top - ftg["y1"]))
        pg.dim_v(xl - 17, P(0, ftg["y0"])[1], yt, xl, _mm(top - ftg["y0"]))
        xr = P(ftg["r_out"], 0)[0]
        pg.dim_v(xr + 10, P(0, ftg["y0"])[1], P(0, 0)[1], xr, _mm(-ftg["y0"]))
        pg.dim_v(xr + 10, P(0, 0)[1], yt, P(wall["r_out"], 0)[0], _mm(top))
    # reinforcement: verticals both faces with an L into the footing, hoops as dots, footing bars
    vt = rb.get("vertical")
    if vt:
        for f in vt["faces"]:
            x = P(f["r"], 0)[0]
            yb_ = P(0, vt["y0"])[1]
            pg.line("REBAR", (x, yb_), (x, P(0, vt["y1"])[1]))
            leg = 12 if f["r"] < (wall["r_in"] + wall["r_out"]) / 2 else -12
            pg.line("REBAR", (x, yb_), (x - leg, yb_))
            pg.text((x - leg / 2, yb_ + 1.2), 2.2, "Ld", "center")
        x = P(vt["faces"][-1]["r"], 0)[0]
        ym = P(0, (vt["y0"] + vt["y1"]) / 2 + 0.3)[1]
        pg.leader([(x, ym), (x + 26, ym + 6), (x + 30, ym + 6)], f"T{vt['dia'] * M:.0f} @ {_mm(cx.num('vert_spacing') / 1000 if cx.num('vert_spacing') else 0)} C/C\n(VERTICAL, EACH FACE)"
                  if cx.num("vert_spacing") else f"{vt['label']}\n(VERTICAL)")
    hoops = rb.get("hoops") or []
    for h in hoops:
        for f in (vt["faces"] if vt else []):
            # hoops sit inside the verticals on each face
            r_h = f["r"] + (h["dia"] / 2 + vt["dia"] / 2) * (1 if f["r"] < (wall["r_in"] + wall["r_out"]) / 2 else -1)
            pg.circle("REBAR", P(r_h, h["y"]), max(v.L(h["dia"]) / 2, 0.5))
        if not vt:
            pg.circle("REBAR", P(h["r"], h["y"]), max(v.L(h["dia"]) / 2, 0.5))
    if hoops:
        p = P(vt["faces"][0]["r"] if vt else hoops[0]["r"], hoops[len(hoops) // 2]["y"])
        pg.leader([p, (p[0] - 34, p[1] + 10), (p[0] - 38, p[1] + 10)], f"{rb.get('hoop_label', '')}\n(HORIZONTAL)",
                  align="right")
    fr = rb.get("footing_radial")
    if fr and ftg:
        y = P(0, fr["y"])[1]
        pg.line("REBAR", P(fr["r0"], fr["y"]), P(fr["r1"], fr["y"]))
        for xe in (fr["r0"], fr["r1"]):
            pg.line("REBAR", P(xe, fr["y"]), (P(xe, 0)[0], y + 5))
        sp = cx.num("dist_spacing")
        dd = cx.num("dist_bar_dia")
        if sp and dd:
            r = fr["r0"] + 0.05
            while r < fr["r1"] - 0.04:
                pg.circle("REBAR", P(r, fr["y"] + fr["dia"] / 2 + dd / 2000), max(v.L(dd / 1000) / 2, 0.4))
                r += sp / 1000
        p = P(fr["r0"] + 0.3, fr["y"])
        lab = f"T{fr['dia'] * M:.0f} @ {cx.num('spacing'):g} C/C (B)" if cx.num("spacing") else fr["label"]
        pg.leader([p, (p[0] - 30, p[1] - 16), (p[0] - 34, p[1] - 16)], lab + (f"\nT{dd:g} @ {sp:g} C/C DISTRIBUTION" if sp and dd else ""),
                  align="right")
    if an.get("n"):
        xb = P(an["radius"], 0)[0]
        pg.line("ANCHOR", (xb, P(0, an["y_bottom"])[1]), (xb, yt + 10))
        pl = max(v.L(an.get("plate") or 0.1) / 2, 2)
        pg.solid("ANCHOR", xb - pl, P(0, an["y_bottom"])[1] - 1, xb + pl, P(0, an["y_bottom"])[1])
        pg.leader([(xb, yt + 6), (xb - 26, yt + 24), (xb - 30, yt + 24)], f"M{an['dia'] * M:.0f} ANCHOR BOLT", align="right")
    # levels
    xl = P(r_b, 0)[0] + 22
    for lv, nm in ((top, "T.O.C"), (0.0, "FGL"), ((ftg or wall)["y0"], "B.O.F")):
        pg.level(xl, P(0, lv)[1], cx.el(lv), nm)
    hpp = cx.hpp()
    if hpp is not None:
        pg.level(xl, P(0, hpp)[1], cx.el(hpp), "HPP")
    pg.text((P(wall["r_out"], 0)[0] + 4, yt + 3), 2.6, "OUTER SIDE")
    pg.text((P(wall["r_in"], 0)[0] - 4, yt + 3), 2.6, "INNER SIDE", "right")
    pg.title((P(r_a, 0)[0] + P(r_b, 0)[0]) / 2, 28, "DETAIL-A", f"(SHOWING R/F)  (SCALE 1:{sc})", h=6.0)


def _section_22(pg: Page, cx: Ctx, x0: float, y0: float) -> None:
    """Plan cut through the ringwall above the footing: verticals on both faces, hoops, anchor bolt."""
    wall, vt, an = cx.wall, cx.rb.get("vertical"), cx.an
    if not (wall and vt):
        return
    t = wall["r_out"] - wall["r_in"]
    L = 1.5
    sc = _fit(L, t + 0.2, 150, 70, (5, 8, 10, 15, 20, 25))
    s = M / sc
    pg.rect("CONCRETE", x0, y0, x0 + L * s, y0 + t * s)
    pg.hatch_rect(x0, y0, x0 + L * s, y0 + t * s, step=3.0)
    sp = cx.num("vert_spacing")
    if sp:
        for f in vt["faces"]:
            y = y0 + (wall["r_out"] - f["r"]) * s
            x = x0 + 0.05 * s
            while x < x0 + L * s - 1:
                pg.circle("REBAR", (x - x0 + x0, y), max(vt["dia"] * s / 2, 0.6))
                x += sp / 1000 * s
            pg.line("REBAR", (x0 + 2, y + (1.6 if f["r"] < wall["r_out"] - t / 2 else -1.6)),
                    (x0 + L * s - 2, y + (1.6 if f["r"] < wall["r_out"] - t / 2 else -1.6)))
    if an.get("n"):
        yb = y0 + (wall["r_out"] - an["radius"]) * s
        pg.circle("ANCHOR", (x0 + L * s / 2, yb), max(an["dia"] * s / 2, 1))
        pg.leader([(x0 + L * s / 2 + 2, yb), (x0 + L * s + 8, yb + 12), (x0 + L * s + 12, yb + 12)], f"M{an['dia'] * M:.0f} ANCHOR BOLT")
    pg.dim_v(x0 - 6, y0, y0 + t * s, x0, _mm(t))
    pg.text((x0 + L * s / 2, y0 + t * s + 3), 2.4, "OUTER FACE", "center")
    pg.text((x0 + L * s / 2, y0 - 5), 2.4, "INNER FACE", "center")
    pg.title(x0 + L * s / 2, y0 - 16, "SECTION 2-2", f"(SCALE 1:{sc})", h=5.0)


def _bar_schedule(pg: Page, cx: Ctx, x: float, y_top: float) -> None:
    rows = rebar_schedule(cx.g)
    if not rows:
        return
    tab = [["MARK", "LOCATION", "BAR", "NUMBER", "LENGTH (m)", "WEIGHT (kg)"]]
    for r in rows:
        tab.append([r[0], r[1], r[2], r[3], f"{r[4]:,.1f}", f"{r[5]:,.0f}"])
    tab.append(["", "TOTAL (LAPS AND WASTAGE NOT INCLUDED)", "", "", "", f"{sum(r[5] for r in rows):,.0f}"])
    pg.text((x, y_top + 3), 3.2, "BAR SCHEDULE")
    pg.table(x, y_top, [0, 14, 84, 98, 136, 158, 180], tab, rh=6, h=2.1)


def sheet3(d: Dxf, x0: float, cx: Ctx, n_sheets: int) -> None:
    pg = Page(d, x0)
    tank = cx.inp.meta.tank_id or ""
    _frame(pg, cx, ["FOUNDATION DETAIL DRAWING FOR STORAGE TANK", tank, "SECTIONS AND REINFORCEMENT DETAILS"], 3, n_sheets)
    y = _keyplan_box(pg, cx)
    y = _panel_text(pg, y, "NOTES: -", ["ALL DIMENSIONS ARE IN MM AND ALL LEVELS ARE IN METRES UNLESS NOTED OTHERWISE.",
                                       "REFER GENERAL NOTES ON SHEET 1.",
                                       "LAP AND DEVELOPMENT LENGTHS (Ld) AS PER IS 456 CL. 26.2."])
    y = _panel_text(pg, y, "LEGENDS: -", LEGENDS, numbered=False)
    cov = cx.num("cover")
    if cov:
        _panel_text(pg, y, "CLEAR COVERS:", [f"FOUNDATION AND RINGWALL - {cov:g} MM"], numbered=False, bullet=True)
    _section_11(pg, cx)
    _detail_a(pg, cx)
    _section_22(pg, cx, 430, 280)
    _bar_schedule(pg, cx, 430, 190)


# ---------------------------------------------------------------- public

SHEETS = [
    ("FOUNDATION PLAN", sheet1),
    ("ANCHOR BOLT PLAN AND DETAIL", sheet2),
    ("SECTIONS AND REINFORCEMENT DETAILS", sheet3),
]


def supported(inp: DesignInput) -> bool:
    g = geometry(inp)
    names = {r["name"] for r in g["rings"]}
    return "ringwall" in names


def build(inp: DesignInput, result: Optional[dict] = None) -> tuple[Dxf, list[tuple[float, str]]]:
    """Draw the sheet set; returns the DXF and the x origin and title of each sheet."""
    from ..design.run import with_derived
    cx = Ctx(with_derived(inp), result)
    d = Dxf()
    out = []
    gap = 60.0
    for i, (title, fn) in enumerate(SHEETS):
        x0 = i * (A1W + gap)
        fn(d, x0, cx, len(SHEETS))
        out.append((x0, title))
    return d, out


def build_sheet_dxf(inp: DesignInput, result: Optional[dict] = None) -> bytes:
    d, _ = build(inp, result)
    return d.render(ltscale=1.0).encode("ascii")


# ---------------------------------------------------------------- PDF (same sheets)

ACI_RGB = {1: (0.85, 0.1, 0.1), 2: (0.75, 0.6, 0.0), 3: (0.1, 0.55, 0.2), 4: (0.0, 0.55, 0.65), 5: (0.1, 0.25, 0.75),
           6: (0.6, 0.1, 0.6), 7: (0, 0, 0), 8: (0.5, 0.5, 0.5), 30: (0.85, 0.45, 0.0), 32: (0.55, 0.35, 0.15),
           40: (0.8, 0.5, 0.0), 140: (0.1, 0.35, 0.6), 150: (0.1, 0.3, 0.8)}


def draw_pdf_pages(c, d: Dxf, sheets: list[tuple[float, str]], page_w: float, page_h: float, colour: bool = True) -> None:
    """Draw each A1 sheet scaled onto one page of a ReportLab canvas (A3 landscape gives half size)."""
    from reportlab.lib.units import mm as MMU
    from .cad import LAYERS
    k = min(page_w / (A1W * MMU), page_h / (A1H * MMU)) * MMU
    for x0, _ in sheets:
        c.saveState()
        ops = [o for o in d.ops if _in_sheet(o, x0)]

        def T(p):
            return ((p[0] - x0) * k, p[1] * k)

        for o in ops:
            kind, layer = o[0], o[1]
            col, lt = LAYERS.get(layer, (7, "CONTINUOUS"))
            rgb = ACI_RGB.get(col, (0, 0, 0)) if colour else (0, 0, 0)
            c.setStrokeColorRGB(*rgb)
            c.setFillColorRGB(*rgb)
            thin = layer in ("HATCH", "DIM", "LEADER", "CENTRE", "HIDDEN", "WMM", "FILL", "IMPROVED", "TABLE", "SOIL", "DRAIN")
            c.setLineWidth(0.18 if thin else (0.5 if layer in ("CONCRETE", "FRAME", "TANK", "REBAR", "ANCHOR") else 0.3))
            if lt == "CENTER":
                c.setDash([6, 1.5, 1, 1.5])
            elif lt == "DASHED":
                c.setDash([3, 1.5])
            else:
                c.setDash([])
            if kind == "line":
                a, b = T(o[2]), T(o[3])
                c.line(a[0], a[1], b[0], b[1])
            elif kind == "poly":
                pts = [T(p) for p in o[2]]
                pth = c.beginPath()
                pth.moveTo(*pts[0])
                for p in pts[1:]:
                    pth.lineTo(*p)
                if o[3]:
                    pth.close()
                c.drawPath(pth, stroke=1, fill=0)
            elif kind == "circle":
                p = T(o[2])
                c.circle(p[0], p[1], o[3] * k, stroke=1, fill=0)
            elif kind == "solid":
                pts = [T(p) for p in o[2]]
                c.setDash([])
                pth = c.beginPath()
                pth.moveTo(*pts[0])
                for p in pts[1:]:
                    pth.lineTo(*p)
                pth.close()
                c.drawPath(pth, stroke=0, fill=1)
            elif kind == "text":
                _, _, p, h, s, align, rot, valign = o
                s = s.replace("%%c", "\u00d8").replace("%%d", "\u00b0").replace("%%p", "\u00b1")
                fs = h * k / 0.72
                px, py = T(p)
                c.saveState()
                c.translate(px, py)
                if rot:
                    c.rotate(rot)
                dy = {"base": 0, "bottom": 0.15 * fs, "middle": -0.36 * fs, "top": -0.72 * fs}[valign]
                c.setFont("Helvetica", fs)
                if align == "center":
                    c.drawCentredString(0, dy, s)
                elif align == "right":
                    c.drawRightString(0, dy, s)
                else:
                    c.drawString(0, dy, s)
                c.restoreState()
        c.restoreState()
        c.showPage()


def _in_sheet(o, x0: float) -> bool:
    if o[0] in ("line",):
        x = o[2][0]
    elif o[0] in ("poly", "solid"):
        x = o[2][0][0]
    else:
        x = o[2][0]
    return x0 - 1 <= x <= x0 + A1W + 1


def build_sheet_pdf(inp: DesignInput, result: Optional[dict] = None, colour: bool = True) -> bytes:
    """The same three sheets as a PDF, one A3 landscape page each (half of A1: plot scales halve)."""
    import io
    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.pdfgen import canvas
    d, sheets = build(inp, result)
    buf = io.BytesIO()
    W, H = landscape(A3)
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle(f"Foundation drawings {inp.meta.tank_id or ''}".strip())
    draw_pdf_pages(c, d, sheets, W, H, colour)
    c.save()
    return buf.getvalue()
