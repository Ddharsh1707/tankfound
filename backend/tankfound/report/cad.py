"""AutoCAD drawings (DXF) of the foundation at real size.

The file is plain ASCII DXF, release 12 (AC1009), which every AutoCAD version opens (and can save as DWG), as do
BricsCAD, DraftSight, LibreCAD and most CAD viewers. Model space is drawn 1:1 in millimetres. Each drawing sits in
its own A1 frame drawn at that drawing's plot scale, so a frame plotted to A1 at the scale in its title block gives
a correct drawing. Dimensions are drawn as lines and text (exploded dimensions) with their exact values.

Every number comes from the same geometry model the checks and the 3D model use: nothing is added here.
"""
from __future__ import annotations

import math
from datetime import date
from typing import Iterable, Optional

from ..design.geometry import geometry
from ..design.run import DesignInput
from .. import __version__
from .drawings import rebar_schedule

# ---------------------------------------------------------------- DXF writer

# name: (AutoCAD colour index, linetype)
LAYERS = {
    "0": (7, "CONTINUOUS"), "FRAME": (7, "CONTINUOUS"), "TITLE": (7, "CONTINUOUS"),
    "CONCRETE": (5, "CONTINUOUS"), "PCC": (8, "CONTINUOUS"), "FILL": (2, "CONTINUOUS"),
    "SOIL": (32, "CONTINUOUS"), "IMPROVED": (3, "DASHED"), "GWT": (150, "DASHED"),
    "TANK": (4, "CONTINUOUS"), "ANCHOR": (30, "CONTINUOUS"), "PILE": (6, "CONTINUOUS"),
    "REBAR": (1, "CONTINUOUS"), "CENTRE": (1, "CENTER"), "DIM": (140, "CONTINUOUS"),
    "TEXT": (7, "CONTINUOUS"), "LEVEL": (40, "CONTINUOUS"), "TABLE": (7, "CONTINUOUS"),
    "HATCH": (8, "CONTINUOUS"), "WMM": (3, "CONTINUOUS"), "HIDDEN": (8, "DASHED"), "LEADER": (7, "CONTINUOUS"),
    "DRAIN": (5, "DASHED"),
}


ASCII = {"Ø": "%%c", "±": "%%p", "°": "%%d", "²": "2", "³": "3", "×": "x", "≥": ">=", "≤": "<=", "–": "-",
         "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "…": "...", "÷": "/", "·": "-"}


def _a(s: str) -> str:
    out = "".join(ASCII.get(c, c) for c in str(s))
    return out.encode("ascii", "replace").decode("ascii")


class Dxf:
    def __init__(self) -> None:
        self.e: list[str] = []
        self.ops: list[tuple] = []          # the same entities, for drawing the sheets into a PDF
        self.xmin = self.ymin = math.inf
        self.xmax = self.ymax = -math.inf

    def _ext(self, *pts) -> None:
        for x, y in pts:
            self.xmin, self.xmax = min(self.xmin, x), max(self.xmax, x)
            self.ymin, self.ymax = min(self.ymin, y), max(self.ymax, y)

    def _put(self, *pairs) -> None:
        for code, val in pairs:
            if isinstance(val, float):
                val = f"{val:.4f}"
            self.e.append(f"{code:>3}\n{val}")

    def line(self, layer, a, b) -> None:
        self._ext(a, b)
        self.ops.append(("line", layer, (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))))
        self._put((0, "LINE"), (8, layer), (10, float(a[0])), (20, float(a[1])), (30, 0.0),
                  (11, float(b[0])), (21, float(b[1])), (31, 0.0))

    def rect(self, layer, x0, y0, x1, y1) -> None:
        self.poly(layer, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], closed=True)

    def poly(self, layer, pts, closed=False) -> None:
        pts = list(pts)
        self._ext(*pts)
        self.ops.append(("poly", layer, [(float(x), float(y)) for x, y in pts], closed))
        self._put((0, "POLYLINE"), (8, layer), (66, 1), (10, 0.0), (20, 0.0), (30, 0.0), (70, 1 if closed else 0))
        for x, y in pts:
            self._put((0, "VERTEX"), (8, layer), (10, float(x)), (20, float(y)), (30, 0.0))
        self._put((0, "SEQEND"), (8, layer))

    def circle(self, layer, c, r) -> None:
        self._ext((c[0] - r, c[1] - r), (c[0] + r, c[1] + r))
        self.ops.append(("circle", layer, (float(c[0]), float(c[1])), float(r)))
        self._put((0, "CIRCLE"), (8, layer), (10, float(c[0])), (20, float(c[1])), (30, 0.0), (40, float(r)))

    def solid(self, layer, x0, y0, x1, y1) -> None:
        """Filled rectangle."""
        self._ext((x0, y0), (x1, y1))
        self.ops.append(("solid", layer, [(float(x0), float(y0)), (float(x1), float(y0)), (float(x1), float(y1)), (float(x0), float(y1))]))
        self._put((0, "SOLID"), (8, layer), (10, float(x0)), (20, float(y0)), (30, 0.0), (11, float(x1)), (21, float(y0)),
                  (31, 0.0), (12, float(x0)), (22, float(y1)), (32, 0.0), (13, float(x1)), (23, float(y1)), (33, 0.0))

    def tri(self, layer, a, b, c) -> None:
        """Filled triangle (arrow heads, section marks)."""
        self._ext(a, b, c)
        self.ops.append(("solid", layer, [tuple(map(float, a)), tuple(map(float, b)), tuple(map(float, c))]))
        self._put((0, "SOLID"), (8, layer), (10, float(a[0])), (20, float(a[1])), (30, 0.0), (11, float(b[0])), (21, float(b[1])),
                  (31, 0.0), (12, float(c[0])), (22, float(c[1])), (32, 0.0), (13, float(c[0])), (23, float(c[1])), (33, 0.0))

    def dot(self, layer, c, r) -> None:
        """Filled circle (bar in section): a donut made of a zero-width polyline would need R13; use a circle
        and a small solid so it reads as a filled bar at any zoom."""
        self.circle(layer, c, r)
        s = r * 0.7
        self.solid(layer, c[0] - s, c[1] - s, c[0] + s, c[1] + s)

    def text(self, layer, p, h, s, align="left", rot=0.0, valign="base") -> None:
        s = _a(s)
        if not s:
            return
        w = len(s) * h * 0.8
        self._ext(p, (p[0] + (w if rot == 0 else 0), p[1] + (w if rot else h)))
        self.ops.append(("text", layer, (float(p[0]), float(p[1])), float(h), s, align, float(rot), valign))
        hcode = {"left": 0, "center": 1, "right": 2}[align]
        vcode = {"base": 0, "bottom": 1, "middle": 2, "top": 3}[valign]
        pairs = [(0, "TEXT"), (8, layer), (10, float(p[0])), (20, float(p[1])), (30, 0.0), (40, float(h)), (1, s)]
        if rot:
            pairs.append((50, float(rot)))
        if hcode or vcode:
            pairs += [(72, hcode), (11, float(p[0])), (21, float(p[1])), (31, 0.0), (73, vcode)]
        self._put(*pairs)

    def render(self, ltscale: float = 20.0) -> str:
        """Header, tables and blocks from the AutoCAD-tested template, then the entities."""
        import re
        from .dxf_template import HEAD, TAIL
        if self.xmin == math.inf:
            self.xmin = self.ymin = 0.0
            self.xmax = self.ymax = 1.0

        def setvar(txt, var, x, y, z=True):
            key = f"  9\n{var}\n 10\n"
            i = txt.index(key) + len(key)
            j = txt.index("\n 20\n", i)
            k = txt.index("\n", j + 5)
            out = txt[:i] + f"{x:.3f}" + "\n 20\n" + f"{y:.3f}"
            if z:
                m = txt.index("\n 30\n", k)
                n = txt.index("\n", m + 5)
                return out + "\n 30\n0.0" + txt[n:]
            return out + txt[k:]

        head = HEAD.replace("  9\n$LTSCALE\n 40\n20.0\n", f"  9\n$LTSCALE\n 40\n{ltscale:g}\n")
        head = setvar(head, "$EXTMIN", self.xmin, self.ymin)
        head = setvar(head, "$EXTMAX", self.xmax, self.ymax)
        head = setvar(head, "$LIMMIN", self.xmin, self.ymin, z=False)
        head = setvar(head, "$LIMMAX", self.xmax, self.ymax, z=False)
        return head + ("\n".join(self.e) + "\n" if self.e else "") + TAIL


# ---------------------------------------------------------------- drafting helpers (mm)

class Sheet:
    """One A1 frame at a plot scale; all sizes given in paper mm are multiplied by the scale."""
    A1 = (841.0, 594.0)

    def __init__(self, dxf: Dxf, x0: float, y0: float, scale: float):
        self.d, self.x0, self.y0, self.s = dxf, x0, y0, scale
        self.W, self.H = self.A1[0] * scale, self.A1[1] * scale

    def p(self, mm: float) -> float:          # paper mm -> model mm
        return mm * self.s

    def frame(self, title: str, number: str, inp: DesignInput, notes: Iterable[str] = ()) -> None:
        d, s = self.d, self.s
        x0, y0, W, H = self.x0, self.y0, self.W, self.H
        d.rect("FRAME", x0, y0, x0 + W, y0 + H)
        m = self.p(10)
        d.rect("FRAME", x0 + m, y0 + m, x0 + W - m, y0 + H - m)
        # title block 180 x 66 paper mm, bottom right
        bw, bh = self.p(180), self.p(66)
        bx, by = x0 + W - m - bw, y0 + m
        d.rect("TITLE", bx, by, bx + bw, by + bh)
        rows = [("Project", inp.meta.project_name or ""), ("Tank", inp.meta.tank_id or ""),
                ("Drawing", title), ("Drawing no.", number),
                ("Scale", f"1:{s:g} on A1"), ("Units", "Dimensions in mm, levels in m"),
                ("Revision", inp.meta.revision or ""), ("Date", date.today().isoformat())]
        rh = bh / len(rows)
        for i, (k, v) in enumerate(rows):
            y = by + bh - (i + 1) * rh
            if i:
                d.line("TITLE", (bx, y + rh), (bx + bw, y + rh))
            d.text("TITLE", (bx + self.p(2), y + rh * 0.3), self.p(2.2), k)
            d.text("TITLE", (bx + self.p(30), y + rh * 0.3), self.p(2.6 if k == "Drawing" else 2.2), v)
        d.line("TITLE", (bx + self.p(28), by), (bx + self.p(28), by + bh))
        d.text("TITLE", (bx, by + bh + self.p(2)), self.p(1.8),
               f"tankfound {__version__} - drawn from the design input; every value is the checked design value")
        # notes above the title block
        ny = by + bh + self.p(8)
        for t in reversed(list(notes)):
            d.text("TEXT", (bx, ny), self.p(2.2), t)
            ny += self.p(4)
        d.text("TEXT", (bx, ny + self.p(2)), self.p(2.8), "NOTES")

    def dim_h(self, xa, xb, y_obj_a, y_obj_b, y, label=None) -> None:
        """Horizontal dimension between xa and xb, dimension line at y, extension lines from the object points."""
        d = self.d
        if abs(xb - xa) < 0.5:
            return
        over, gap, tick = self.p(1.5), self.p(1.0), self.p(1.4)
        sgn = 1 if y >= max(y_obj_a, y_obj_b) else -1
        for x, yo in ((xa, y_obj_a), (xb, y_obj_b)):
            d.line("DIM", (x, yo + sgn * gap), (x, y + sgn * over))
            d.line("DIM", (x - tick, y - tick), (x + tick, y + tick))
        d.line("DIM", (xa, y), (xb, y))
        txt = label if label is not None else f"{abs(xb - xa):.0f}"
        h = self.p(2.5)
        if abs(xb - xa) > len(_a(txt)) * h * 0.85:
            d.text("DIM", ((xa + xb) / 2, y + self.p(1)), h, txt, "center", valign="bottom")
        else:
            d.text("DIM", (max(xa, xb) + self.p(2), y + self.p(1)), h, txt, "left", valign="bottom")

    def dim_v(self, x, ya, yb, x_obj_a, x_obj_b, label=None) -> None:
        d = self.d
        if abs(yb - ya) < 0.5:
            return
        over, gap, tick = self.p(1.5), self.p(1.0), self.p(1.4)
        sgn = 1 if x >= max(x_obj_a, x_obj_b) else -1
        for y, xo in ((ya, x_obj_a), (yb, x_obj_b)):
            d.line("DIM", (xo + sgn * gap, y), (x + sgn * over, y))
            d.line("DIM", (x - tick, y - tick), (x + tick, y + tick))
        d.line("DIM", (x, ya), (x, yb))
        txt = label if label is not None else f"{abs(yb - ya):.0f}"
        h = self.p(2.5)
        if abs(yb - ya) > len(_a(txt)) * h * 0.85:
            d.text("DIM", (x - self.p(1), (ya + yb) / 2), h, txt, "center", rot=90, valign="bottom")
        else:
            d.text("DIM", (x + self.p(2), min(ya, yb) - self.p(3)), h, txt, "left")

    def level(self, x, y, label, name, left=True) -> None:
        """Level mark: triangle on the line, level and name beside it."""
        d, t = self.d, self.p(2.2)
        d.poly("LEVEL", [(x, y), (x - t, y + t * 1.4), (x + t, y + t * 1.4)], closed=True)
        d.line("LEVEL", (x - self.p(12), y), (x + self.p(12), y))
        txt = f"{label}  {name}"
        if left:
            d.text("LEVEL", (x - self.p(14), y + self.p(0.8)), self.p(2.2), txt, "right", valign="bottom")
        else:
            d.text("LEVEL", (x + self.p(14), y + self.p(0.8)), self.p(2.2), txt, "left", valign="bottom")

    def heading(self, x, y, s) -> None:
        self.d.text("TEXT", (x, y), self.p(5), s)


def _lv(y_m: float) -> str:
    return f"{'+' if y_m >= -0.0005 else '-'}{abs(y_m):.3f}"


M = 1000.0      # m -> mm


# ---------------------------------------------------------------- drawings

def _plan(sh: Sheet, g: dict) -> None:
    """Plan of the foundation: every circle at real size, bolts at their positions, diameters dimensioned."""
    d = sh.d
    cx, cy = sh.x0 + sh.W * 0.42, sh.y0 + sh.H * 0.5
    rings = {r["name"]: r for r in g["rings"]}
    shell = g.get("shell")
    ground = g.get("ground") or {}
    im = ground.get("improved")
    sh.heading(sh.x0 + sh.p(20), sh.y0 + sh.H - sh.p(25), "PLAN OF FOUNDATION")
    circles = []
    for r in g["rings"]:
        lay = {"concrete": "CONCRETE", "pcc": "PCC"}.get(r["kind"])
        if not lay:
            continue
        for rad in (r["r_in"], r["r_out"]):
            if rad > 1e-3:
                d.circle(lay, (cx, cy), rad * M)
                circles.append((rad, r["name"], "inner" if rad == r["r_in"] else "outer"))
    if shell:
        d.circle("TANK", (cx, cy), shell["r"] * M)
    if im:
        d.circle("IMPROVED", (cx, cy), im["r"] * M)
    an = g.get("anchors")
    if an and an.get("n"):
        d.circle("CENTRE", (cx, cy), an["radius"] * M)
        for x, y in an["positions"]:
            d.circle("ANCHOR", (cx + x * M, cy + y * M), an["dia"] * M / 2)
    pl = g.get("piles")
    if pl and pl.get("n"):
        for x, y in pl["positions"]:
            d.circle("PILE", (cx + x * M, cy + y * M), pl["dia"] * M / 2)
    rmax = max([im["r"] if im else 0] + [r["r_out"] for r in g["rings"]] + [shell["r"] if shell else 0])
    ext = rmax * M + sh.p(15)
    d.line("CENTRE", (cx - ext, cy), (cx + ext, cy))
    d.line("CENTRE", (cx, cy - ext), (cx, cy + ext))
    # diameter dimensions stacked above the plan
    items = []
    if shell:
        items.append((shell["r"], f"%%c{2 * shell['r'] * M:.0f} TANK"))
    for rad, nm, side in circles:
        items.append((rad, f"%%c{2 * rad * M:.0f} {nm.upper()} {side.upper()}"))
    if an and an.get("n"):
        items.append((an["radius"], f"%%c{2 * an['radius'] * M:.0f} BOLT CIRCLE"))
    if im:
        items.append((im["r"], f"%%c{2 * im['r'] * M:.0f} TREATED ZONE"))
    seen = set()
    k = 0
    for rad, lab in sorted(items, key=lambda t: t[0]):
        key = round(rad * M)
        if key in seen:
            continue
        seen.add(key)
        y = cy + rmax * M + sh.p(12) + k * sh.p(7)
        sh.dim_h(cx - rad * M, cx + rad * M, cy, cy, y, lab)
        k += 1
    notes = []
    if an and an.get("n"):
        pitch = 2 * math.pi * an["radius"] / an["n"]
        notes.append(f"{an['n']} anchor bolts M{an['dia'] * M:.0f} equally spaced on %%c{2 * an['radius'] * M:.0f} "
                     f"bolt circle, pitch {pitch * M:.0f} along the circle")
    if pl and pl.get("n"):
        notes.append(f"{pl['n']} piles %%c{pl['dia'] * M:.0f}")
    y = sh.y0 + sh.p(40)
    for t in notes:
        d.text("TEXT", (sh.x0 + sh.p(20), y), sh.p(2.8), t)
        y -= sh.p(5)


def section_region(g: dict) -> tuple[float, float, float, float]:
    """Part of the foundation the section drawing shows (m): from inside the ringwall to beyond the edge."""
    rings = {r["name"]: r for r in g["rings"]}
    ftg, wall = rings.get("footing"), rings.get("ringwall")
    shell = g.get("shell")
    edge = max(r["r_out"] for r in g["rings"])
    R = shell["r"] if shell else edge
    xa = (ftg or wall)["r_in"] - 1.5 if wall else R - 3.5
    y_found = min(r["y0"] for r in g["rings"])
    return xa, edge + 2.5, y_found - 2.0, max(r["y1"] for r in g["rings"]) + 1.2


def _fit(w_m: float, h_m: float, w_mm: float, h_mm: float) -> float:
    """Largest standard plot scale at which a w x h (m) drawing fits a w_mm x h_mm area of the sheet."""
    for sc in (5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500):
        if w_m * M / sc <= w_mm and h_m * M / sc <= h_mm:
            return sc
    return 1000


def _section(sh: Sheet, g: dict) -> None:
    """Section through the foundation at the shell, real size, with reinforcement, anchor, soil and levels."""
    d = sh.d
    rings = {r["name"]: r for r in g["rings"]}
    ftg, wall, raft, pcc = rings.get("footing"), rings.get("ringwall"), rings.get("raft"), rings.get("PCC")
    main = wall or raft
    shell = g.get("shell")
    R = shell["r"] if shell else (main["r_out"] if main else 10.0)
    edge = max(r["r_out"] for r in g["rings"])
    ground = g.get("ground") or {}
    y_found = min(r["y0"] for r in g["rings"])
    xa_m, xb_m, ya_m, yb_m = section_region(g)
    # placement: the region centred in the drawing area (paper x 60..560, y 130..560)
    ox = sh.x0 + sh.p(310) - (xa_m + xb_m) / 2 * M
    oy = sh.y0 + sh.p(345) - (ya_m + yb_m) / 2 * M

    def P(r, y):
        return (ox + r * M, oy + y * M)

    def clip_r(r):
        return min(max(r, xa_m), xb_m)

    sh.heading(sh.x0 + sh.p(20), sh.y0 + sh.H - sh.p(25), "SECTION THROUGH FOUNDATION AT TANK SHELL")
    # ground: FGL, soil layer boundaries, groundwater, improved zone
    d.line("SOIL", P(xa_m, 0), P(xb_m, 0))
    for L in ground.get("layers", []):
        if ya_m < L["y0"] < 0:
            d.line("SOIL", P(xa_m, L["y0"]), P(xb_m, L["y0"]))
            d.text("SOIL", (P(xb_m, L["y0"])[0] - sh.p(2), P(xb_m, L["y0"])[1] + sh.p(1)), sh.p(2.0),
                   f"{L['name']} below {_lv(L['y0'])}", "right")
    gw = ground.get("gwt_y")
    if gw is not None and ya_m < gw <= 0.001:
        d.line("GWT", P(xa_m, gw - 0.02), P(xb_m, gw - 0.02))
        d.text("GWT", (P(xa_m, gw)[0] + sh.p(2), P(xa_m, gw)[1] - sh.p(4)), sh.p(2.2), f"GROUNDWATER {_lv(gw)}")
    im = ground.get("improved")
    if im:
        top = min(im["y1"], 0)
        bot = max(im["y0"], ya_m)
        xr = clip_r(im["r"])
        d.line("IMPROVED", P(xa_m, top), P(xr, top))
        if im["r"] <= xb_m:
            d.line("IMPROVED", P(xr, top), P(xr, bot))
        if im["y0"] >= ya_m:
            d.line("IMPROVED", P(xa_m, bot), P(xr, bot))
        d.text("IMPROVED", (P(xa_m, bot)[0] + sh.p(2), P(xa_m, bot)[1] + sh.p(2)), sh.p(2.4),
               f"IMPROVED GROUND: NET SBC >= {im['sbc_net']:.0f} kPa (zone %%c{2 * im['r'] * M:.0f}, to {_lv(im['y0'])})")
    # concrete and fill outlines, clipped to the region (a break line where cut)
    for r in g["rings"]:
        lay = {"concrete": "CONCRETE", "pcc": "PCC", "fill": "FILL"}.get(r["kind"], "FILL")
        a, b = clip_r(r["r_in"]), clip_r(r["r_out"])
        if b - a < 1e-4:
            continue
        x0, y0 = P(a, r["y0"])
        x1, y1 = P(b, r["y1"])
        d.rect(lay, x0, y0, x1, y1)
    pad = g.get("pad")
    if pad:
        a = clip_r(pad["r_in"])
        d.line("FILL", P(a, pad["y1"]), P(clip_r(pad["r_out"]), pad["y1"]))
        d.text("FILL", (P(a, pad["y1"])[0] + sh.p(3), P(a, (pad["y0"] + pad["y1"]) / 2)[1]), sh.p(2.4),
               "TANK PAD FILL (COMPACTED)")
    # break line at the cut
    zz = [P(xa_m, ya_m + 0.3)]
    yy = ya_m + 0.3
    step = (yb_m - 0.3 - yy) / 8
    for i in range(8):
        yy += step
        zz.append(P(xa_m + (0.08 if i % 2 == 0 else -0.08), yy))
    d.poly("FRAME", zz)
    # tank shell and bottom plate
    if shell:
        ys = shell["courses"][0]["y0"]
        t = shell["courses"][0]["t_mm"]
        d.rect("TANK", P(R, ys)[0] - t / 2, P(R, ys)[1], P(R, ys)[0] + t / 2, P(R, yb_m - 0.1)[1])
        d.text("TANK", (P(R, yb_m - 0.3)[0] + sh.p(2), P(R, yb_m - 0.3)[1]), sh.p(2.4), f"TANK SHELL t = {t:g}")
    bp = g.get("bottom_plate")
    if bp:
        d.rect("TANK", P(clip_r(0), bp["y"])[0], P(0, bp["y"])[1], P(min(bp["r"], xb_m), 0)[0], P(0, bp["y"] + bp["t"])[1])
    # reinforcement
    rb = g.get("rebar") or {}
    for h in rb.get("hoops", []):
        if xa_m <= h["r"] <= xb_m:
            d.dot("REBAR", P(h["r"], h["y"]), h["dia"] * M / 2)
    v = rb.get("vertical")
    if v:
        for f in v["faces"]:
            d.line("REBAR", P(f["r"], v["y0"]), P(f["r"], v["y1"]))
    fr = rb.get("footing_radial")
    if fr:
        d.line("REBAR", P(clip_r(fr["r0"]), fr["y"]), P(clip_r(fr["r1"]), fr["y"]))
    for k in ("raft_bottom", "raft_top"):
        m = rb.get(k)
        if m and raft:
            d.line("REBAR", P(xa_m, m["y"]), P(clip_r(raft["r_out"] - (m["y"] - raft["y0"]) * 0 - 0.075), m["y"]))
            # bars of the other direction in section, at their spacing
            sp = m.get("spacing") or 0.15
            r0 = raft["r_out"] - 0.075
            x = r0
            while x > xa_m:
                d.dot("REBAR", P(x, m["y"] + (m["dia"] if k == "raft_bottom" else -m["dia"])), m["dia"] * M / 2)
                x -= sp
    # anchor bolt with head plate
    an = g.get("anchors")
    if an and an.get("n") and main:
        x = an["radius"]
        top_c = main["y1"]
        dd = an["dia"] * M / 2
        d.line("ANCHOR", (P(x, an["y_bottom"])[0] - dd, P(x, an["y_bottom"])[1]), (P(x, top_c + 0.25)[0] - dd, P(x, top_c + 0.25)[1]))
        d.line("ANCHOR", (P(x, an["y_bottom"])[0] + dd, P(x, an["y_bottom"])[1]), (P(x, top_c + 0.25)[0] + dd, P(x, top_c + 0.25)[1]))
        pl = (an.get("plate") or 0.1) * M / 2
        px, py = P(x, an["y_bottom"])
        d.solid("ANCHOR", px - pl, py - 20, px + pl, py)
    # piles
    pl_ = g.get("piles")
    if pl_ and pl_.get("n"):
        xs = sorted({round(math.hypot(px, py), 3) for px, py in pl_["positions"]})
        for r_ in xs:
            if xa_m <= r_ <= xb_m:
                a = P(r_ - pl_["dia"] / 2, max(pl_["y_bottom"], ya_m))
                b = P(r_ + pl_["dia"] / 2, pl_["y_top"])
                d.rect("PILE", a[0], a[1], b[0], b[1])

    # dimensions: horizontal chain under the foundation, vertical columns to the right
    yb_pcc = (pcc["y0"] if pcc else y_found)
    row1, row2 = P(0, yb_pcc)[1] - sh.p(10), P(0, yb_pcc)[1] - sh.p(18)
    cols = [P(edge, 0)[0] + sh.p(10) + i * sh.p(9) for i in range(5)]
    if wall and ftg:
        for a_, b_ in ((ftg["r_in"], wall["r_in"]), (wall["r_in"], wall["r_out"]), (wall["r_out"], ftg["r_out"])):
            sh.dim_h(P(a_, 0)[0], P(b_, 0)[0], P(0, ftg["y0"])[1], P(0, ftg["y0"])[1], row1)
        sh.dim_h(P(ftg["r_in"], 0)[0], P(ftg["r_out"], 0)[0], P(0, ftg["y0"])[1], P(0, ftg["y0"])[1], row2)
        sh.dim_v(cols[0], P(0, ftg["y0"])[1], P(0, ftg["y1"])[1], P(ftg["r_out"], 0)[0], P(ftg["r_out"], 0)[0])
        sh.dim_v(cols[1], P(0, wall["y0"])[1], P(0, wall["y1"])[1], P(wall["r_out"], 0)[0], P(wall["r_out"], 0)[0])
        sh.dim_v(cols[2], P(0, ftg["y0"])[1], P(0, 0)[1], P(ftg["r_out"], 0)[0], P(ftg["r_out"], 0)[0])
        if wall["y1"] > 0:
            sh.dim_v(cols[3], P(0, 0)[1], P(0, wall["y1"])[1], P(wall["r_out"], 0)[0], P(wall["r_out"], 0)[0])
    elif wall:
        sh.dim_h(P(wall["r_in"], 0)[0], P(wall["r_out"], 0)[0], P(0, wall["y0"])[1], P(0, wall["y0"])[1], row1)
        sh.dim_v(cols[0], P(0, wall["y0"])[1], P(0, wall["y1"])[1], P(wall["r_out"], 0)[0], P(wall["r_out"], 0)[0])
        sh.dim_v(cols[1], P(0, wall["y0"])[1], P(0, 0)[1], P(wall["r_out"], 0)[0], P(wall["r_out"], 0)[0])
    if raft:
        sh.dim_v(cols[0], P(0, raft["y0"])[1], P(0, raft["y1"])[1], P(raft["r_out"], 0)[0], P(raft["r_out"], 0)[0])
        sh.dim_v(cols[1], P(0, raft["y0"])[1], P(0, 0)[1], P(raft["r_out"], 0)[0], P(raft["r_out"], 0)[0])
        if shell:
            sh.dim_h(P(R, 0)[0], P(raft["r_out"], 0)[0], P(0, raft["y0"])[1], P(0, raft["y0"])[1], row1)
    if pcc:
        base = ftg or raft or wall
        sh.dim_v(cols[-1], P(0, pcc["y0"])[1], P(0, pcc["y1"])[1], P(pcc["r_out"], 0)[0], P(pcc["r_out"], 0)[0])
        if base and pcc["r_out"] - base["r_out"] > 1e-4:
            sh.dim_h(P(base["r_out"], 0)[0], P(pcc["r_out"], 0)[0], P(0, pcc["y0"])[1], P(0, pcc["y0"])[1],
                     P(0, pcc["y0"])[1] - sh.p(5))
    if an and an.get("n") and main:
        top_c = P(0, main["y1"])[1]
        xb_ = P(an["radius"], 0)[0]
        if wall:
            sh.dim_h(P(wall["r_in"], 0)[0], xb_, top_c, top_c, top_c + sh.p(8))
            sh.dim_h(xb_, P(wall["r_out"], 0)[0], top_c, top_c, top_c + sh.p(8))
        sh.dim_v(xb_ + sh.p(6), P(0, an["y_bottom"])[1], top_c, xb_, xb_)
    # levels at the left
    xl = P(xa_m, 0)[0] - sh.p(6)
    marks = [(0.0, "FGL")]
    for nm, lv in (g.get("levels") or {}).items():
        if nm != "FGL" and ya_m <= lv <= yb_m:
            marks.append((lv, nm.upper()))
    if pcc:
        marks.append((pcc["y0"], "BOTTOM OF PCC"))
    done = {}
    for lv, nm in sorted(marks, key=lambda t: -t[0]):
        k = round(lv, 3)
        done[k] = done.get(k, []) + [nm]
    for k, nms in done.items():
        sh.level(xl, P(0, k)[1], _lv(k), " / ".join(nms))
    # bar callouts
    notes = []
    if rb.get("hoops"):
        notes.append(f"RINGWALL HOOPS: {rb.get('hoop_label', '')}")
    if v:
        notes.append(f"RINGWALL VERTICALS: {v.get('label', '')}")
    if fr:
        notes.append(f"FOOTING: {fr['label']}")
    for k, nm in (("raft_bottom", "RAFT BOTTOM"), ("raft_top", "RAFT TOP")):
        if rb.get(k):
            notes.append(f"{nm}: {rb[k]['label']}")
    if an and an.get("n"):
        notes.append(f"ANCHORS: {an['n']} M{an['dia'] * M:.0f}, embedment {(main['y1'] - an['y_bottom']) * M:.0f}, "
                     f"head plate {(an.get('plate') or 0) * M:.0f} SQ (projection above concrete: tank vendor)")
    y = sh.y0 + sh.p(110)
    for t in notes:
        d.text("TEXT", (sh.x0 + sh.p(20), y), sh.p(2.6), t)
        y -= sh.p(5)


def _anchor_detail(sh: Sheet, g: dict) -> None:
    d = sh.d
    an = g.get("anchors")
    rings = {r["name"]: r for r in g["rings"]}
    w = rings.get("ringwall") or rings.get("raft")
    if not (an and an.get("n") and w):
        return
    top = w["y1"]
    r_in = w["r_in"] if rings.get("ringwall") else an["radius"] - 0.4
    r_out = w["r_out"]
    ox = sh.x0 + sh.p(330) - (r_in + r_out) / 2 * M
    oy = sh.y0 + sh.p(300) - ((an["y_bottom"] - 0.25) + top + 0.25) / 2 * M

    def P(r, y):
        return (ox + r * M, oy + y * M)

    sh.heading(sh.x0 + sh.p(20), sh.y0 + sh.H - sh.p(25), "ANCHOR BOLT DETAIL")
    yb = an["y_bottom"] - 0.25
    x0, y0 = P(r_in, yb)
    x1, y1 = P(r_out, top)
    d.line("CONCRETE", (x0, y1), (x1, y1))
    d.line("CONCRETE", (x0, y0), (x0, y1))
    d.line("CONCRETE", (x1, y0), (x1, y1))
    zz = [(x0, y0)]
    n = 10
    for i in range(1, n + 1):
        zz.append((x0 + (x1 - x0) * i / n, y0 + (sh.p(1.5) if i % 2 else 0)))
    d.poly("FRAME", zz)
    x = an["radius"]
    dd = an["dia"] * M / 2
    xb, yb_ = P(x, an["y_bottom"])
    proj = 0.25
    d.line("ANCHOR", (xb - dd, yb_), (xb - dd, P(0, top + proj)[1]))
    d.line("ANCHOR", (xb + dd, yb_), (xb + dd, P(0, top + proj)[1]))
    pl = (an.get("plate") or 0.1) * M / 2
    d.solid("ANCHOR", xb - pl, yb_ - 20, xb + pl, yb_)
    d.line("CENTRE", (xb, yb_ - sh.p(6)), (xb, P(0, top + proj)[1] + sh.p(6)))
    sh.dim_h(x0, xb, y1, y1, y1 + sh.p(8))
    sh.dim_h(xb, x1, y1, y1, y1 + sh.p(8))
    sh.dim_h(xb - pl, xb + pl, yb_ - 20, yb_ - 20, yb_ - sh.p(8))
    sh.dim_v(x1 + sh.p(10), yb_, y1, xb, x1)
    d.text("TEXT", (x0, P(0, top + proj)[1] + sh.p(10)), sh.p(2.8),
           f"M{an['dia'] * M:.0f} ANCHOR BOLT, HEAD PLATE {pl * 2:.0f} x {pl * 2:.0f}")
    d.text("TEXT", (x0, P(0, top + proj)[1] + sh.p(5)), sh.p(2.2),
           "Projection above concrete, chair and nuts: tank vendor's drawing")


def _schedule(sh: Sheet, g: dict, x: float, y: float) -> None:
    d = sh.d
    rows = rebar_schedule(g)
    if not rows:
        return
    cols = [0, 14, 70, 84, 130, 158, 180]
    head = ["MARK", "LOCATION", "BAR", "NUMBER", "TOTAL LENGTH (m)", "WEIGHT (kg)"]
    rh = sh.p(6)
    d.text("TEXT", (x, y + sh.p(4)), sh.p(3.5), "REINFORCEMENT SCHEDULE (laps not included)")
    allrows = [head] + [[r[0], r[1], r[2], r[3], f"{r[4]:,.1f}", f"{r[5]:,.1f}"] for r in rows]
    tot = sum(r[5] for r in rows)
    allrows.append(["", "TOTAL", "", "", "", f"{tot:,.1f}"])
    for i, row in enumerate(allrows):
        yy = y - (i + 1) * rh
        d.line("TABLE", (x, yy + rh), (x + sh.p(cols[-1]), yy + rh))
        for j, c in enumerate(row):
            d.text("TABLE", (x + sh.p(cols[j] + 1.5), yy + rh * 0.3), sh.p(2.2), c)
    yl = y - len(allrows) * rh
    d.line("TABLE", (x, yl), (x + sh.p(cols[-1]), yl))
    for c in cols:
        d.line("TABLE", (x + sh.p(c), y), (x + sh.p(c), yl))


def _treated(sh: Sheet, g: dict) -> None:
    """Section through the whole tank showing the zone of ground to treat."""
    d = sh.d
    gr = g.get("ground") or {}
    im = gr.get("improved")
    if not im:
        return
    shell = g.get("shell")
    cx = sh.x0 + sh.W * 0.42
    top_m = shell["courses"][-1]["y1"] if shell else 3.0
    oy = min(sh.y0 + sh.H - sh.p(60) - top_m * M, sh.y0 + sh.H * 0.62)
    sh.heading(sh.x0 + sh.p(20), sh.y0 + sh.H - sh.p(25), "ZONE OF GROUND TO TREAT (SECTION THROUGH TANK)")

    def P(r, y):
        return (cx + r * M, oy + y * M)

    ext = im["r"] + 3
    d.line("SOIL", P(-ext, 0), P(ext, 0))
    a, b = P(-im["r"], im["y0"]), P(im["r"], im["y1"])
    d.rect("IMPROVED", a[0], a[1], b[0], b[1])
    for r in g["rings"]:
        if r["kind"] in ("concrete", "pcc"):
            for s_ in (-1, 1):
                lo, hi = sorted((s_ * r["r_in"], s_ * r["r_out"]))
                p0, p1 = P(lo, r["y0"]), P(hi, r["y1"])
                d.rect("CONCRETE" if r["kind"] == "concrete" else "PCC", p0[0], p0[1], p1[0], p1[1])
    if shell:
        top = shell["courses"][-1]["y1"]
        p0, p1 = P(-shell["r"], shell["courses"][0]["y0"]), P(shell["r"], top)
        d.rect("TANK", p0[0], p0[1], p1[0], p1[1])
        sh.dim_h(p0[0], p1[0], p1[1], p1[1], p1[1] + sh.p(8), f"%%c{2 * shell['r'] * M:.0f} TANK")
        sh.dim_v(p1[0] + sh.p(10), p0[1], p1[1], p1[0], p1[0], f"{(top - shell['courses'][0]['y0']) * M:.0f} SHELL HEIGHT")
    edge = max(r["r_out"] for r in g["rings"])
    sh.dim_h(P(-im["r"], 0)[0], P(im["r"], 0)[0], a[1], a[1], a[1] - sh.p(12))
    sh.dim_h(P(edge, 0)[0], P(im["r"], 0)[0], a[1], a[1], a[1] - sh.p(6))
    sh.dim_v(P(im["r"], 0)[0] + sh.p(10), a[1], b[1], b[0], b[0])
    sh.level(P(-ext, 0)[0] - sh.p(2), b[1], _lv(im["y1"]), "TOP OF TREATED ZONE")
    sh.level(P(-ext, 0)[0] - sh.p(2), a[1], _lv(im["y0"]), "BOTTOM OF TREATED ZONE")
    vol = math.pi * im["r"] ** 2 * (im["y1"] - im["y0"])
    d.text("IMPROVED", ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), sh.p(3.5),
           f"TREATED ZONE %%c{2 * im['r'] * M:.0f} x {(im['y1'] - im['y0']) * M:.0f} DEEP = {vol:,.0f} m3, "
           f"NET SBC >= {im['sbc_net']:.0f} kPa", "center", valign="middle")


def build_dxf(inp: DesignInput) -> bytes:
    """The construction drawing set. Ringwall foundations: three A1 sheets in the EPC layout (foundation plan,
    anchor bolts, sections and reinforcement; see sheetset.py). Other methods: the real-size drawings below."""
    from .sheetset import build_sheet_dxf, supported
    if supported(inp):
        return build_sheet_dxf(inp)
    return build_dxf_model(inp)


def build_dxf_model(inp: DesignInput) -> bytes:
    """All drawings in one DXF at real size in model space: plan, section with reinforcement and schedule, anchor
    detail, treated zone."""
    g = geometry(inp)
    dxf = Dxf()
    x = 0.0
    gap = 20000.0
    # plan at a scale that fits the largest circle on A1
    rmax = max([r["r_out"] for r in g["rings"]] + [(g.get("shell") or {}).get("r", 0)]
               + [((g.get("ground") or {}).get("improved") or {}).get("r", 0)])
    plan_scale = next(s for s in (50, 75, 100, 125, 150, 200, 250, 300, 400, 500)
                      if (2 * rmax * M + 60 * s) / s <= 440 and (2 * rmax * M + 120 * s) / s <= 560)
    sheets = []
    s1 = Sheet(dxf, x, 0.0, plan_scale)
    _plan(s1, g)
    sheets.append((s1, "FOUNDATION PLAN", "TF-01"))
    x += s1.W + gap
    xa_, xb_, ya_, yb_ = section_region(g)
    s2 = Sheet(dxf, x, 0.0, _fit(xb_ - xa_ + 1.2, yb_ - ya_ + 0.8, 520, 420))
    _section(s2, g)
    _schedule(s2, g, s2.x0 + s2.p(20), s2.y0 + s2.p(85))
    sheets.append((s2, "SECTION AT SHELL WITH REINFORCEMENT", "TF-02"))
    x += s2.W + gap
    if (g.get("anchors") or {}).get("n"):
        s3 = Sheet(dxf, x, 0.0, 5)
        _anchor_detail(s3, g)
        sheets.append((s3, "ANCHOR BOLT DETAIL", "TF-03"))
        x += s3.W + gap
    if ((g.get("ground") or {}).get("improved")):
        s4 = Sheet(dxf, x, 0.0, plan_scale)
        _treated(s4, g)
        sheets.append((s4, "ZONE OF GROUND TO TREAT", f"TF-0{len(sheets) + 1}"))
    common = ["All dimensions in millimetres; levels in metres relative to finished ground level (FGL).",
              "Model space is drawn 1:1 in mm. Plot each frame to A1 at the scale in its title block.",
              "Dimensions are the design values the checks were run with."]
    for sh, title, no in sheets:
        sh.frame(title, no, inp, common)
    return dxf.render().encode("ascii")


README = """Tank foundation drawings (AutoCAD DXF)

Open {name} in AutoCAD (File > Open, file type DXF), BricsCAD, DraftSight or LibreCAD.
To get a DWG, open it in AutoCAD and use Save As > DWG.

Ringwall foundations: three A1 sheets side by side (use Zoom > Extents):
  1 FOUNDATION PLAN, 2 ANCHOR BOLT PLAN AND DETAIL, 3 SECTIONS AND REINFORCEMENT DETAILS.
  Each sheet is drawn at paper size (1 unit = 1 mm on A1); plot each frame 1:1 on A1.
  Every view is drawn to the scale written under it; every dimension figure is the real size in mm.
Other foundation methods: model space at real size in mm; plot each frame to A1 at the scale in its title block.
"""


def build_dxf_zip(inp: DesignInput) -> bytes:
    """The DXF inside a ZIP, for hosts that only allow common download types."""
    import io
    import zipfile
    name = (inp.meta.tank_id or "tank").replace("&", "").replace(" ", "_").replace("/", "_") + "_foundation_drawings.dxf"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, build_dxf(inp))
        z.writestr("README.txt", README.format(name=name))
    return buf.getvalue()
