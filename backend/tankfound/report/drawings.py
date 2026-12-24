"""Report drawings, drawn to scale from the engine geometry (the same numbers the checks use).

D1 coloured cross-section with reinforcement, anchors, soil layers, improved zone and groundwater;
D2 plan; D3 anchor bolt detail; D4 soil profile; reinforcement schedule.
Colours match the 3D model in the app."""
from __future__ import annotations

import math
from typing import Any, Optional

from reportlab.graphics.shapes import Circle, Drawing, Group, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm

H = colors.HexColor
INK, STEEL, ACCENT = H("#14181f"), H("#3b4656"), H("#0b3d7a")
COL = {"ringwall": H("#4f86e8"), "footing": H("#12a59a"), "raft": H("#8b6cf0"), "PCC": H("#5f6670"),
       "pad": H("#f4cf5d"), "soilover": H("#b48a5c"), "hoop": H("#e11d48"), "vert": H("#f97316"), "ftg": H("#d946ef"),
       "raftB": H("#dc2626"), "raftT": H("#16a34a"), "anchor": H("#f5b301"), "plate": H("#a16207"),
       "improved": colors.Color(0.18, 0.70, 0.42, alpha=0.35), "gwt": H("#1e7ae6"), "shell": H("#2f6fb5"),
       "pile": H("#64748b"), "bottom": H("#1f2a37")}
SOIL = {"fill": H("#cdb08d"), "clay": H("#e0a477"), "soft clay": H("#c49ab8"), "sand": H("#f1dc96"),
        "gravel": H("#c4c9ce"), "rock": H("#a3a5b8"), "deeper": H("#ddd0bd")}


def _txt(d, x, y, s, size=6.0, col=STEEL, anchor="start", bold=False):
    d.add(String(x, y, s, fontSize=size, fontName="Helvetica-Bold" if bold else "Helvetica", fillColor=col,
                 textAnchor=anchor))


def _btxt(d, x, y, s, size=6.0, col=STEEL):
    """Text on a white backing, for labels that sit on coloured areas."""
    d.add(Rect(x - 1, y - 1.5, len(s) * size * 0.5 + 2, size + 1.5, fillColor=colors.Color(1, 1, 1, alpha=0.85),
               strokeColor=None))
    _txt(d, x, y, s, size, col)


def _vtxt(d, x, y, s, size=6.0, col=ACCENT):
    g = Group(String(0, 0, s, fontSize=size, fontName="Helvetica", fillColor=col, textAnchor="middle"))
    g.transform = (0, 1, -1, 0, x, y)
    d.add(g)


def _legend(d, x, y, items, w):
    cx = x
    for col, label in items:
        tw = 9 + len(label) * 3.2
        if cx + tw > x + w:
            cx = x
            y -= 9
        d.add(Rect(cx, y, 6, 6, fillColor=col, strokeColor=INK, strokeWidth=0.2))
        _txt(d, cx + 8, y + 1, label, 5.8)
        cx += tw + 6
    return y


def section(g: dict, width: float = 174 * mm, height: float = 120 * mm) -> Optional[Drawing]:
    rings = {r["name"]: r for r in g.get("rings", [])}
    w = rings.get("ringwall") or rings.get("raft")
    if w is None:
        return None
    raft = "raft" in rings
    f = rings.get("footing") or w
    pcc = rings.get("PCC")
    sh = g.get("shell") or {}
    R = sh.get("r", w["r_out"] - 1.0)
    x0, x1 = ((R - 4.0, w["r_out"] + 2.0) if raft else (f["r_in"] - 2.4, f["r_out"] + 2.0))
    ground = g.get("ground") or {}
    y_found = min(r["y0"] for r in g["rings"])
    y0 = y_found - 2.2
    y1 = w["y1"] + 1.6
    leg_h = 26
    sc = min(width / (x1 - x0), (height - leg_h) / (y1 - y0))
    X = lambda x: (x - x0) * sc
    Y = lambda y: (y - y0) * sc + leg_h
    d = Drawing((x1 - x0) * sc, (y1 - y0) * sc + leg_h)

    def box(r0, r1, ya, yb, col, stroke=INK, sw=0.4):
        a, b = max(r0, x0), min(r1, x1)
        lo, hi = max(ya, y0), min(yb, y1)
        if b > a and hi > lo:
            d.add(Rect(X(a), Y(lo), (b - a) * sc, (hi - lo) * sc, fillColor=col, strokeColor=stroke, strokeWidth=sw))

    # soil layers below ground, then the improved zone
    for L in ground.get("layers", []):
        box(x0, x1, L["y0"], L["y1"], SOIL.get(L.get("kind") or "deeper", SOIL["deeper"]), stroke=None)
        if L["y1"] > y0 and L["y1"] < 0:
            d.add(Line(0, Y(L["y1"]), X(x1), Y(L["y1"]), strokeColor=H("#8a7a62"), strokeWidth=0.3, strokeDashArray=[2, 2]))
    imp = ground.get("improved")
    if imp:
        box(x0, min(imp["r"], x1), imp["y0"], imp["y1"], COL["improved"], stroke=H("#2fb36b"), sw=0.6)
        _txt(d, X(x0) + 3, Y(max(imp["y0"], y0)) + 3, f"improved ground: net SBC >= {float(imp['sbc_net']):.0f} kPa", 6, H("#14733f"), bold=True)
    # pad, soil over footing, PCC, concrete
    pad = g.get("pad")
    if pad:
        box(pad["r_in"], pad["r_out"], pad["y0"], pad["y1"], COL["pad"], stroke=None)
        _txt(d, X(x0) + 3, Y((pad["y0"] + pad["y1"]) / 2), "tank pad fill (compacted)", 6, INK)
    for nm in ("soil over outer projection", "soil over inner projection"):
        if nm in rings:
            r = rings[nm]
            box(r["r_in"], r["r_out"], r["y0"], r["y1"], COL["soilover"], stroke=None)
    if pcc:
        box(pcc["r_in"], pcc["r_out"], pcc["y0"], pcc["y1"], COL["PCC"])
    for nm in ("footing", "ringwall", "raft"):
        if nm in rings:
            r = rings[nm]
            box(r["r_in"], r["r_out"], r["y0"], r["y1"], COL[nm], sw=0.8)
    # ground line and groundwater
    d.add(Line(0, Y(0), X(x1), Y(0), strokeColor=H("#5c4b33"), strokeWidth=0.9))
    at0 = [n for n, lv in (g.get("levels") or {}).items() if n != "FGL" and abs(lv) < 1e-6]
    _txt(d, X(x0) + 8, Y(0) + 2, " / ".join(["FGL"] + at0) + " +0.000", 6, STEEL)
    gw = ground.get("gwt_y")
    if gw is not None and y0 < gw <= 0.01:
        d.add(Line(0, Y(gw) - 0.6, X(x1), Y(gw) - 0.6, strokeColor=COL["gwt"], strokeWidth=0.9, strokeDashArray=[4, 2]))
        if raft:
            _txt(d, X(x1) - 2, Y(gw) - 8, f"groundwater {gw:+.2f}", 6, COL["gwt"], "end")
        else:
            _btxt(d, X(x0) + 8, Y(gw) - 8, f"groundwater {gw:+.2f}", 6, COL["gwt"])
    # piles
    piles = g.get("piles") or {}
    if piles.get("positions"):
        dp = piles["dia"]
        for x, z in piles["positions"]:
            if abs(z) < 1e-6 and x0 <= x <= x1:
                box(x - dp / 2, x + dp / 2, max(piles["y_bottom"], y0), piles["y_top"], COL["pile"])
    # reinforcement
    rb = g.get("rebar") or {}
    v = rb.get("vertical")
    if v:
        for fc in v["faces"]:
            if x0 <= fc["r"] <= x1:
                d.add(Line(X(fc["r"]), Y(v["y0"]), X(fc["r"]), Y(v["y1"]), strokeColor=COL["vert"], strokeWidth=0.9))
    for h in rb.get("hoops", []):
        if x0 <= h["r"] <= x1:
            d.add(Circle(X(h["r"]), Y(h["y"]), max(1.2, h["dia"] / 2 * sc), fillColor=COL["hoop"], strokeColor=None))
    fr = rb.get("footing_radial")
    if fr:
        d.add(Line(X(max(fr["r0"], x0)), Y(fr["y"]), X(min(fr["r1"], x1)), Y(fr["y"]), strokeColor=COL["ftg"], strokeWidth=1.2))
    for key, col in (("raft_bottom", COL["raftB"]), ("raft_top", COL["raftT"])):
        m = rb.get(key)
        if m:
            d.add(Line(X(x0), Y(m["y"]), X(min(x1, w["r_out"] - 0.05)), Y(m["y"]), strokeColor=col, strokeWidth=1.0))
            for off, _ in m["bars"]:
                if x0 <= off <= min(x1, w["r_out"]):
                    d.add(Circle(X(off), Y(m["y_second"]), max(0.9, m["dia"] / 2 * sc), fillColor=col, strokeColor=None))
    # anchor with head plate
    an = g.get("anchors") or {}
    if an.get("n") and x0 <= an["radius"] <= x1:
        r = an["radius"]
        d.add(Line(X(r), Y(an["y_bottom"]), X(r), Y(an["y_top"]), strokeColor=COL["anchor"], strokeWidth=1.8))
        pl = (an.get("plate") or 0.1) / 2
        d.add(Rect(X(r - pl), Y(an["y_bottom"]) - 1.2, 2 * pl * sc, 2.4, fillColor=COL["plate"], strokeColor=None))
    # tank
    if g.get("bottom_plate"):
        bp = g["bottom_plate"]
        d.add(Line(X(x0), Y(bp["y"]), X(min(bp["r"], x1)), Y(bp["y"]), strokeColor=COL["bottom"], strokeWidth=1.6))
    if sh:
        d.add(Line(X(R), Y(w["y1"]), X(R), Y(y1), strokeColor=COL["shell"], strokeWidth=2.0))
        _txt(d, X(R) + 3, Y(y1) - 8, "tank shell", 6, COL["shell"], bold=True)
    # dimensions: own tidy layout (vertical chains in columns right of the foundation, horizontal chains in rows
    # below it); the 3D model's full measurement list is too dense for a 1:50-ish section
    def hdim(xa, xb, y, label):
        if xb - xa < 1e-3 or not (y0 <= y <= y1):
            return
        xa, xb = max(xa, x0), min(xb, x1)
        d.add(Line(X(xa), Y(y), X(xb), Y(y), strokeColor=ACCENT, strokeWidth=0.5))
        for x in (xa, xb):
            d.add(Line(X(x), Y(y) - 2.2, X(x), Y(y) + 2.2, strokeColor=ACCENT, strokeWidth=0.5))
        _txt(d, (X(xa) + X(xb)) / 2, Y(y) + 2.2, label, 5.8, ACCENT, "middle")

    def vdim(x, ya, yb, label):
        if yb - ya < 1e-3 or not (x0 <= x <= x1):
            return
        d.add(Line(X(x), Y(ya), X(x), Y(yb), strokeColor=ACCENT, strokeWidth=0.5))
        for y in (ya, yb):
            d.add(Line(X(x) - 2.2, Y(y), X(x) + 2.2, Y(y), strokeColor=ACCENT, strokeWidth=0.5))
        if (yb - ya) * sc < len(label) * 3.1 + 6:          # too short to write along: write it beside
            _txt(d, X(x) + 3, (Y(ya) + Y(yb)) / 2 - 2, label, 5.8, ACCENT)
        else:
            _vtxt(d, X(x) - 2.4, (Y(ya) + Y(yb)) / 2, label, 5.8)

    edge = max(r["r_out"] for r in g["rings"])
    cols = [edge + 0.3 + 0.38 * i for i in range(4)]
    rows = [y_found - (pcc["y1"] - pcc["y0"] if pcc else 0) - 0.3 - 0.38 * i for i in range(2)]
    if raft:
        vdim(cols[0], w["y0"], w["y1"], f"raft {w['y1'] - w['y0']:.2f}")
        vdim(cols[1], w["y0"], 0.0, f"founding depth {-w['y0']:.2f}")
        if sh:
            hdim(R, w["r_out"], rows[0], f"projection {w['r_out'] - R:.2f}")
    else:
        ftg = rings.get("footing")
        if ftg:
            vdim(cols[0], ftg["y0"], ftg["y1"], f"footing {ftg['y1'] - ftg['y0']:.2f}")
        vdim(cols[1], w["y0"], w["y1"], f"wall ht {w['y1'] - w['y0']:.2f}")
        yf = (rings.get("footing") or w)["y0"]                 # founding level (the PCC is below it)
        vdim(cols[2], yf, 0.0, f"founding depth {-yf:.2f}")
        if w["y1"] > 0:
            vdim(cols[3], 0.0, w["y1"], f"above FGL {w['y1']:.2f}")
        if ftg:
            hdim(ftg["r_in"], w["r_in"], rows[0], f"inner {w['r_in'] - ftg['r_in']:.3f}")
            hdim(w["r_in"], w["r_out"], rows[0], f"wall {w['r_out'] - w['r_in']:.3f}")
            hdim(w["r_out"], ftg["r_out"], rows[0], f"outer {ftg['r_out'] - w['r_out']:.3f}")
            hdim(ftg["r_in"], ftg["r_out"], rows[1], f"footing width {ftg['r_out'] - ftg['r_in']:.3f}")
        else:
            hdim(w["r_in"], w["r_out"], rows[0], f"wall {w['r_out'] - w['r_in']:.3f}")
    # notes for the small items, written in the clear space above the pad
    notes = []
    if an.get("n"):
        emb = w["y1"] - an["y_bottom"]
        if raft:
            notes.append(f"Anchor bolts: {an['n']} x M{an['dia'] * 1000:.0f}, embedment {emb * 1000:.0f} mm, "
                         f"{(w['r_out'] - an['radius']) * 1000:.0f} mm from the raft edge")
        else:
            notes.append(f"Anchor bolts: {an['n']} x M{an['dia'] * 1000:.0f}, embedment {emb * 1000:.0f} mm, "
                         f"{(an['radius'] - w['r_in']) * 1000:.0f} mm from inner face / "
                         f"{(w['r_out'] - an['radius']) * 1000:.0f} mm from outer face")
    if v and rb.get("hoops"):
        notes.append(f"Ringwall: {rb.get('hoop_label', '')}; vertical {v.get('label', '')}")
    if fr:
        notes.append(f"Footing: {fr['label']}")
    for key, nm in (("raft_bottom", "Raft bottom"), ("raft_top", "Raft top")):
        if rb.get(key):
            notes.append(f"{nm}: {rb[key]['label']}")
    if pcc:
        notes.append(f"PCC: {(pcc['y1'] - pcc['y0']) * 1000:.0f} mm thick, "
                     f"{(pcc['r_out'] - (rings.get('footing') or w)['r_out']) * 1000:.0f} mm beyond the concrete")
    note_h = 7.5 * len(notes) + (4 if notes else 0)
    for name, lv in (g.get("levels") or {}).items():
        if name != "FGL" and abs(lv) > 1e-6 and y0 <= lv <= y1:
            d.add(Line(X(x0), Y(lv), X(x0) + 6, Y(lv), strokeColor=STEEL, strokeWidth=0.4))
            _btxt(d, X(x0) + 8, Y(lv) + 1.5, f"{name} {lv:+.3f}", 5.6, STEEL)
    kinds = []
    for L in ground.get("layers", []):
        k = L.get("kind") or "deeper"
        if k not in kinds:
            kinds.append(k)
    items = [(COL[k], t) for k, t in (("ringwall", "ringwall"), ("footing", "footing"), ("raft", "raft"), ("PCC", "PCC"))
             if (k in rings)] + ([(COL["pad"], "pad fill")] if g.get("pad") else []) + [ (COL["hoop"], "hoop bars"), (COL["vert"], "vertical bars"),
                                 (COL["ftg"], "footing bars"), (COL["raftB"], "raft bottom bars"), (COL["raftT"], "raft top bars"),
                                 (COL["anchor"], "anchor bolt + plate"), (COL["gwt"], "groundwater")]
    items = [it for it in items if not ((it[1] == "footing bars" and not fr) or (it[1].startswith("raft ") and not raft)
                                        or (it[1] in ("hoop bars", "vertical bars") and not v))]
    if imp:
        items.append((H("#7fd1a3"), "improved ground"))
    items += [(SOIL.get(k, SOIL["deeper"]), {"fill": "fill above founding level", "deeper": "soil (from soil data)"}.get(k, k)) for k in kinds]
    rows = int(round(-_legend(Drawing(1, 1), 0, 0, items, (x1 - x0) * sc - 4) / 9)) + 1
    bottom = rows * 9 + 6 + note_h                 # legend rows, then the notes
    extra = max(0.0, bottom - leg_h)
    if extra:
        grp = Group(*d.contents)
        grp.transform = (1, 0, 0, 1, 0, extra)
        d.contents = [grp]
        d.height += extra
    d.add(Rect(0, 0, (x1 - x0) * sc, leg_h + extra, fillColor=colors.white, strokeColor=None))
    ny = leg_h + extra - 9 - rows * 9 - 2
    for t in notes:
        _txt(d, 2, ny, t, 5.8, INK)
        ny -= 7.5
    note_h = extra
    _legend(d, 2, leg_h + note_h - 9, items, (x1 - x0) * sc - 4)
    return d


def plan(g: dict, size: float = 120 * mm) -> Optional[Drawing]:
    rings = {r["name"]: r for r in g.get("rings", [])}
    outer = max([r["r_out"] for r in g.get("rings", [])] + [((g.get("ground") or {}).get("improved") or {}).get("r", 0)])
    if outer <= 0:
        return None
    sc = (size - 40) / (2 * outer * 1.05)
    c = size / 2
    d = Drawing(size + 60, size)
    imp = (g.get("ground") or {}).get("improved")
    if imp:
        d.add(Circle(c, c, imp["r"] * sc, fillColor=COL["improved"], strokeColor=H("#2fb36b"), strokeWidth=0.6))
    for nm in ("PCC", "footing", "raft", "ringwall"):
        r = rings.get(nm)
        if not r:
            continue
        d.add(Circle(c, c, r["r_out"] * sc, fillColor=COL[nm], strokeColor=INK, strokeWidth=0.5))
        if r["r_in"] > 0.01:
            inner = COL["pad"] if nm == "ringwall" else (COL["ringwall"] if nm == "footing" else colors.white)
            d.add(Circle(c, c, r["r_in"] * sc, fillColor=inner if nm != "PCC" else COL["footing"], strokeColor=INK, strokeWidth=0.5))
    if "ringwall" in rings and g.get("pad"):
        d.add(Circle(c, c, rings["ringwall"]["r_in"] * sc, fillColor=COL["pad"], strokeColor=INK, strokeWidth=0.5))
    sh = g.get("shell")
    if sh:
        d.add(Circle(c, c, sh["r"] * sc, fillColor=None, strokeColor=COL["shell"], strokeWidth=1.4))
    an = g.get("anchors") or {}
    for x, z in an.get("positions", []):
        d.add(Circle(c + x * sc, c + z * sc, 0.9, fillColor=COL["anchor"], strokeColor=None))
    for x, z in (g.get("piles") or {}).get("positions", []):
        d.add(Circle(c + x * sc, c + z * sc, max(1.2, (g["piles"]["dia"] / 2) * sc), fillColor=COL["pile"], strokeColor=INK, strokeWidth=0.2))
    d.add(Line(c - 4, c, c + 4, c, strokeColor=INK, strokeWidth=0.4))
    d.add(Line(c, c - 4, c, c + 4, strokeColor=INK, strokeWidth=0.4))
    lines = []
    if sh:
        lines.append(f"Tank diameter {2 * sh['r']:.2f} m")
    for nm, lab in (("ringwall", "Ringwall"), ("footing", "Footing"), ("raft", "Raft"), ("PCC", "PCC")):
        r = rings.get(nm)
        if r:
            lines.append(f"{lab}: outer dia {2 * r['r_out']:.2f} m" + (f", inner dia {2 * r['r_in']:.2f} m" if r["r_in"] > 0.01 else ""))
    if an.get("n"):
        lines.append(f"Anchors: {an['n']} M{an['dia'] * 1000:.0f} on {2 * an['radius']:.2f} m bolt circle, "
                     f"pitch {math.pi * 2 * an['radius'] / an['n'] * 1000:.0f} mm")
    if (g.get("piles") or {}).get("n"):
        lines.append(f"Piles: {g['piles']['n']} x dia {g['piles']['dia']:.2f} m")
    if imp:
        lines.append(f"Improved ground: dia {2 * imp['r']:.2f} m minimum")
    for i, t in enumerate(lines):
        _txt(d, size - 8, size - 12 - i * 9, t, 6.2, INK)
    return d


def anchor_detail(g: dict, width: float = 80 * mm, height: float = 80 * mm) -> Optional[Drawing]:
    an = g.get("anchors") or {}
    rings = {r["name"]: r for r in g.get("rings", [])}
    w = rings.get("ringwall") or rings.get("raft")
    if not an.get("n") or not w:
        return None
    rb = an["radius"]
    x0, x1 = rb - 1.0, rb + 1.0
    y_top = w["y1"]
    y0, y1 = an["y_bottom"] - 0.55, y_top + 0.45
    sc = min(width / (x1 - x0), height / (y1 - y0))
    X = lambda x: (x - x0) * sc
    Y = lambda y: (y - y0) * sc
    d = Drawing((x1 - x0) * sc, (y1 - y0) * sc)
    a, b = max(w["r_in"], x0), min(w["r_out"], x1)
    d.add(Rect(X(a), Y(max(w["y0"], y0)), (b - a) * sc, (y_top - max(w["y0"], y0)) * sc, fillColor=COL["ringwall" if "ringwall" in rings else "raft"],
               strokeColor=INK, strokeWidth=0.7))
    d.add(Line(X(rb), Y(an["y_bottom"]), X(rb), Y(an["y_top"]), strokeColor=COL["anchor"], strokeWidth=2.4))
    pl = (an.get("plate") or 0.1) / 2
    d.add(Rect(X(rb - pl), Y(an["y_bottom"]) - 1.6, 2 * pl * sc, 3.2, fillColor=COL["plate"], strokeColor=None))
    emb = y_top - an["y_bottom"]
    d.add(Line(X(rb) + 16, Y(an["y_bottom"]), X(rb) + 16, Y(y_top), strokeColor=ACCENT, strokeWidth=0.5))
    _vtxt(d, X(rb) + 21, (Y(an["y_bottom"]) + Y(y_top)) / 2, f"embedment {emb * 1000:.0f} mm")
    if w["r_in"] > x0:
        ca_in = rb - w["r_in"]
        d.add(Line(X(w["r_in"]), Y(y_top) + 6, X(rb), Y(y_top) + 6, strokeColor=ACCENT, strokeWidth=0.5))
        _txt(d, (X(w["r_in"]) + X(rb)) / 2, Y(y_top) + 8, f"{ca_in * 1000:.0f} mm", 6, ACCENT, "middle")
    if w["r_out"] < x1:
        ca_out = w["r_out"] - rb
        d.add(Line(X(rb), Y(y_top) + 6, X(w["r_out"]), Y(y_top) + 6, strokeColor=ACCENT, strokeWidth=0.5))
        _txt(d, (X(w["r_out"]) + X(rb)) / 2, Y(y_top) + 8, f"{ca_out * 1000:.0f} mm", 6, ACCENT, "middle")
    _txt(d, 2, Y(y1) - 8, f"M{an['dia'] * 1000:.0f} anchor, head plate {pl * 2000:.0f} mm square", 6.2, INK, bold=True)
    d.height += 12                                   # caption below the drawing, clear of the concrete
    grp = Group(*d.contents)
    grp.transform = (1, 0, 0, 1, 0, 12)
    d.contents = [grp]
    _txt(d, 2, 3, "Bolt projection above concrete and chair: tank vendor", 5.6, STEEL)
    return d


def soil_profile(g: dict, width: float = 80 * mm, height: float = 95 * mm) -> Optional[Drawing]:
    ground = g.get("ground") or {}
    layers = ground.get("layers") or []
    if not layers:
        return None
    ybot = min(L["y0"] for L in layers)
    sc = (height - 10) / (0 - ybot)
    Y = lambda y: (y - ybot) * sc + 4
    d = Drawing(width, height)
    colw = 18 * mm
    for L in layers:
        d.add(Rect(0, Y(L["y0"]), colw, (L["y1"] - L["y0"]) * sc, fillColor=SOIL.get(L.get("kind") or "deeper", SOIL["deeper"]),
                   strokeColor=INK, strokeWidth=0.3))
        th = L["y1"] - L["y0"]
        _txt(d, colw + 4, (Y(L["y0"]) + Y(L["y1"])) / 2 - 2, f"{L['name'][:38]} ({th:.1f} m)" + (" compressible" if L.get("compressible") else ""), 5.8, INK)
        _txt(d, -1 + 0, Y(L["y1"]) - 6, "", 5)
    imp = ground.get("improved")
    if imp:
        d.add(Rect(2, Y(imp["y0"]), colw - 4, (imp["y1"] - imp["y0"]) * sc, fillColor=COL["improved"], strokeColor=H("#2fb36b"), strokeWidth=0.6))
    gw = ground.get("gwt_y")
    if gw is not None and gw >= ybot:
        d.add(Line(0, Y(gw), colw + 2, Y(gw), strokeColor=COL["gwt"], strokeWidth=1.0, strokeDashArray=[3, 2]))
        _txt(d, colw + 4, Y(gw) + 2, f"groundwater {gw:+.2f} m", 5.8, COL["gwt"])
    for y in range(0, int(math.floor(ybot)) - 1, -2):
        if y >= ybot:
            d.add(Line(colw, Y(y), colw + 2, Y(y), strokeColor=INK, strokeWidth=0.3))
    return d


def rebar_schedule(g: dict) -> list[list[Any]]:
    """Bar marks with counts and lengths, excluding laps, hooks and bends."""
    rb = g.get("rebar") or {}
    kg = lambda d_mm: 0.00617 * d_mm ** 2
    rows: list[list[Any]] = []
    hoops = rb.get("hoops") or []
    if hoops:
        d = hoops[0]["dia"] * 1000
        L = sum(2 * math.pi * h["r"] for h in hoops)
        rows.append(["R1", "Ringwall hoops (both faces)", f"T{d:.0f}", f"{len(hoops)} rings", L, L * kg(d)])
    v = rb.get("vertical")
    if v:
        d = v["dia"] * 1000
        n = sum(fc["count"] for fc in v["faces"])
        L = n * (v["y1"] - v["y0"])
        rows.append(["R2", "Ringwall verticals (both faces)", f"T{d:.0f}", f"{n} bars x {v['y1'] - v['y0']:.2f} m", L, L * kg(d)])
    fr = rb.get("footing_radial")
    if fr:
        d = fr["dia"] * 1000
        L = fr["count"] * (fr["r1"] - fr["r0"])
        rows.append(["F1", "Footing bottom, radial", f"T{d:.0f}", f"{fr['count']} bars x {fr['r1'] - fr['r0']:.2f} m", L, L * kg(d)])
    for mark, key, lab in (("B1", "raft_bottom", "Raft bottom mesh, each way"), ("T1", "raft_top", "Raft top mesh, each way")):
        m = rb.get(key)
        if m:
            d = m["dia"] * 1000
            L = 2 * sum(2 * h for _, h in m["bars"])
            rows.append([mark, lab, f"T{d:.0f}", f"{len(m['bars'])} bars each way", L, L * kg(d)])
    return rows


def treated_zone(z: dict, width: float = 174 * mm, height: float = 70 * mm) -> Drawing:
    """D6: section through the treated zone with its exact size and levels."""
    d = Drawing(width, height)
    pad = 14 * mm
    sx = (width - 2 * pad) / z["diameter"]
    depth = z["thickness"] - z["top_level"] + 1.0
    sy = min((height - 22 * mm) / depth, sx * 4)

    def X(r):
        return width / 2 + r * sx

    def Y(y):
        return height - 8 * mm - (0.5 - y) * sy

    d.add(Rect(0, 0, width, Y(0), fillColor=SOIL["deeper"], strokeColor=None))
    R = z["radius"]
    d.add(Rect(X(-R), Y(z["bottom_level"]), 2 * R * sx, z["thickness"] * sy, fillColor=COL["improved"],
               strokeColor=H("#14733f"), strokeWidth=0.8, strokeDashArray=[3, 2]))
    rf = z["outer_foundation_diameter"] / 2
    d.add(Rect(X(-rf), Y(z["top_level"]), 2 * rf * sx, 2.5, fillColor=COL["footing"], strokeColor=INK, strokeWidth=0.3))
    d.add(Line(0, Y(0), width, Y(0), strokeColor=H("#6b4f2a"), strokeWidth=0.6))
    _txt(d, 2, Y(0) + 2, "FGL ±0.000", 6, H("#6b4f2a"))
    _txt(d, width / 2, Y((z["top_level"] + z["bottom_level"]) / 2), f"Treated zone Ø {z['diameter']:.2f} m × "
         f"{z['thickness']:.2f} m = {z['volume']:,.0f} m3", 8, H("#14733f"), "middle", True)
    yb = Y(z["bottom_level"]) - 7
    d.add(Line(X(-R), yb, X(R), yb, strokeColor=ACCENT, strokeWidth=0.5))
    for x in (X(-R), X(R)):
        d.add(Line(x, yb - 2, x, yb + 2, strokeColor=ACCENT, strokeWidth=0.5))
    _txt(d, width / 2, yb - 7, f"{z['diameter']:.2f} m = foundation Ø {z['outer_foundation_diameter']:.2f} m + "
         f"{z['beyond_edge']:.2f} m each side", 6.5, ACCENT, "middle")
    xr = X(R) + 5
    d.add(Line(xr, Y(z["top_level"]), xr, Y(z["bottom_level"]), strokeColor=ACCENT, strokeWidth=0.5))
    for y in (z["top_level"], z["bottom_level"]):
        d.add(Line(xr - 2, Y(y), xr + 2, Y(y), strokeColor=ACCENT, strokeWidth=0.5))
        _txt(d, xr + 3, Y(y) - 2, f"{y:+.3f}", 6, ACCENT)
    _txt(d, X(-rf), Y(z["top_level"]) + 4, f"foundation Ø {z['outer_foundation_diameter']:.2f} m", 6, INK)
    return d
