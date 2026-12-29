"""Parametric geometry of the tank and its foundation, for the 3D model.

Every coordinate comes from the same inputs (and the same ringwall layout
function) the checks use, so the drawn model cannot drift from the
calculation. The web viewer only renders this JSON.

Frame: metres, origin at the tank centre at finished ground level (FGL), y up.
Ring solids are given as (r_in, r_out, y0, y1) and are drawn as lathe solids.
"""
from __future__ import annotations

import math
from typing import Any, Callable

from .run import WALL_ONLY, Acc, DesignInput, Missing, ringwall, validate_inputs


def geometry(inp: DesignInput) -> dict[str, Any]:
    errors = validate_inputs(inp)
    out: dict[str, Any] = {"units": "m", "frame": "origin at tank centre on FGL, y up", "missing": [],
                           "rings": [], "dims": []}

    def part(name: str, fn: Callable[[Acc], Any]) -> Any:
        a = Acc(inp, errors)
        try:
            return fn(a)
        except Missing as m:
            out["missing"].append({"part": name, "inputs": m.keys})
        except (ValueError, ArithmeticError, TypeError, KeyError) as e:
            out["missing"].append({"part": name, "inputs": [f"error: {e}"]})
        return None

    # ---------------------------------------------------------- foundation
    method = inp.meta.method

    def raft_foundation(a: Acc) -> dict:
        from .methods import raft
        rf = raft(a)
        Rr, t, Df = rf["Dr"] / 2, rf["t"], rf["Df"]
        yb, yt = -Df, -Df + t
        rings = [{"name": "raft", "kind": "concrete", "r_in": 0.0, "r_out": Rr, "y0": yb, "y1": yt}]
        pcc_t, off = a.opt("pcc_t"), a.opt("pcc_offset")
        if pcc_t and off is not None:
            rings.append({"name": "PCC", "kind": "pcc", "r_in": 0.0, "r_out": Rr + off, "y0": yb - pcc_t, "y1": yb})
        R = a.v("D") / 2
        dims = [{"label": f"Raft dia {2 * Rr:.2f} m", "a": [-Rr, yb - 0.3, 0], "b": [Rr, yb - 0.3, 0]},
                {"label": f"Raft thk {t:.2f} m", "a": [Rr + 0.3, yb, 0], "b": [Rr + 0.3, yt, 0]},
                {"label": f"Projection {rf['proj']:.2f} m", "a": [R, yt + 0.2, 0], "b": [Rr, yt + 0.2, 0]},
                {"label": f"Founding depth {Df:.2f} m", "a": [Rr + 1.0, 0, 0], "b": [Rr + 1.0, yb, 0]}]
        return {"rings": rings, "pad": None, "levels": {"FGL": 0.0, "underside of raft": yb, "top of raft": yt},
                "dims": dims, "R": R, "y_wall_top": yt, "y_footing_top": yb, "y_found": yb, "raft_r": Rr,
                "r_wall": None, "footing": (0.0, Rr), "wall_h": 0.0, "t": t}

    def foundation(a: Acc) -> dict:
        if method in ("raft", "piled_raft"):
            return raft_foundation(a)
        if method == "other":
            raise Missing(["foundation geometry is engineer-defined"])
        D = a.v("D")
        rw = ringwall(a)
        R = D / 2.0
        xw, b, t, Dft, Df = rw["xw"], rw["b"], rw["t"], rw["Dft"], rw["Df"]
        hw, hs = a.v("wall_h"), rw["hs"]
        r_ftg_in = R - xw
        r_ftg_out = r_ftg_in + b
        y_fb, y_ft = -Df, -Df + Dft
        y_wt = y_ft + hw
        rings = [
            {"name": "footing", "kind": "concrete", "r_in": r_ftg_in, "r_out": r_ftg_out, "y0": y_fb, "y1": y_ft},
            {"name": "ringwall", "kind": "concrete", "r_in": R - t / 2, "r_out": R + t / 2, "y0": y_ft, "y1": y_wt},
        ] if Dft > 0 else [
            {"name": "ringwall", "kind": "concrete", "r_in": R - t / 2, "r_out": R + t / 2, "y0": y_ft, "y1": y_wt},
        ]
        if rw["outer"] > 0 and hs > 0:
            rings.append({"name": "soil over outer projection", "kind": "fill",
                          "r_in": R + t / 2, "r_out": r_ftg_out, "y0": y_ft, "y1": y_ft + hs})
        pcc_t, off = a.opt("pcc_t"), a.opt("pcc_offset")
        if pcc_t and off is not None:
            rings.append({"name": "PCC", "kind": "pcc", "r_in": r_ftg_in - off, "r_out": r_ftg_out + off,
                          "y0": y_fb - pcc_t, "y1": y_fb})
        pad = {"name": "tank pad fill", "kind": "fill", "r_in": 0.0, "r_out": R - t / 2, "y0": y_ft, "y1": y_wt}
        levels = {"FGL": 0.0, "underside of footing": y_fb, "top of footing": y_ft, "top of ringwall": y_wt} \
            if Dft > 0 else {"FGL": 0.0, "underside of ringwall": y_fb, "top of ringwall": y_wt}
        dims = [
            {"label": f"Wall thk {t:.2f} m", "a": [R - t / 2, y_wt + 0.15, 0], "b": [R + t / 2, y_wt + 0.15, 0]},
            {"label": f"Wall ht {hw:.2f} m", "a": [R + t / 2 + 0.2, y_ft, 0], "b": [R + t / 2 + 0.2, y_wt, 0]},
            {"label": f"Founding depth {Df:.2f} m", "a": [r_ftg_out + 1.5, 0, 0], "b": [r_ftg_out + 1.5, y_fb, 0]},
        ]
        if Dft > 0:
            dims += [{"label": f"Footing width {b:.2f} m", "a": [r_ftg_in, y_fb - 0.15, 0], "b": [r_ftg_out, y_fb - 0.15, 0]},
                     {"label": f"Footing thk {Dft:.2f} m", "a": [r_ftg_out + 0.2, y_fb, 0], "b": [r_ftg_out + 0.2, y_ft, 0]}]
        return {"rings": rings, "pad": pad, "levels": levels, "dims": dims, "R": R, "y_wall_top": y_wt,
                "y_footing_top": y_ft, "y_found": y_fb, "r_wall": (R - t / 2, R + t / 2), "footing": (r_ftg_in, r_ftg_out),
                "wall_h": hw, "t": t}

    f = part("foundation", foundation)
    if f:
        out["rings"] += f["rings"]
        if f["pad"]:
            out["pad"] = f["pad"]
        out["levels"] = f["levels"]
        out["dims"] += f["dims"]
    y0 = f["y_wall_top"] if f else 0.0

    # ---------------------------------------------------------- tank
    def tank(a: Acc) -> dict:
        D, H = a.v("D"), a.v("H_shell")
        rows = a.table("shell_courses")
        courses, y = [], y0
        for i, r in enumerate(rows):
            h, th = float(r["height_m"]), float(r["thickness_mm"])
            if h <= 0 or th <= 0:
                raise ValueError(f"course {i + 1}: height and thickness must be > 0")
            courses.append({"n": i + 1, "y0": y, "y1": y + h, "t_mm": th})
            y += h
        if not math.isclose(y - y0, H, abs_tol=0.01):
            raise ValueError(f"shell courses sum to {y - y0:.3f} m, shell height is {H} m")
        return {"r": D / 2.0, "courses": courses, "y_top": y,
                "dims": [{"label": f"Tank dia {D:.2f} m", "a": [-D / 2, y + 0.6, 0], "b": [D / 2, y + 0.6, 0]},
                         {"label": f"Shell ht {H:.2f} m", "a": [-D / 2 - 1.0, y0, 0], "b": [-D / 2 - 1.0, y, 0]}]}

    tk = part("shell", tank)
    if tk:
        out["shell"] = {"r": tk["r"], "courses": tk["courses"]}
        out["dims"] += tk["dims"]

    def liquid(a: Acc) -> dict:
        return {"r": a.v("D") / 2.0, "y0": y0, "y1": y0 + a.v("HL")}

    out["liquid"] = part("liquid", liquid)

    def bottom(a: Acc) -> dict:
        return {"r": a.v("bottom_plate_dia") / 2.0, "t": a.v("bottom_plate_t") / 1000.0, "y": y0}

    out["bottom_plate"] = part("bottom plate", bottom)

    def roof(a: Acc) -> dict:
        typ = a.v("roof_type")
        R = a.v("D") / 2.0
        y = y0 + a.v("H_shell")
        if typ in ("flat", "floating"):
            return {"type": typ, "y_base": y, "rise": 0.0, "r": R}
        # cone: rise = slope x R; dome drawn as a spherical cap with the same rise (display)
        return {"type": typ, "y_base": y, "rise": a.v("roof_slope") * R, "r": R}

    out["roof"] = part("roof", roof)

    # ---------------------------------------------------------- anchors
    def anchors(a: Acc) -> dict | None:
        n = int(a.v("n_anchors"))
        if n == 0:
            return {"n": 0, "positions": []}
        rb = a.v("bolt_circle") / 2.0
        emb = a.v("anchor_embedment")
        d = a.v("anchor_dia") / 1000.0
        pos = [[rb * math.cos(2 * math.pi * i / n), rb * math.sin(2 * math.pi * i / n)] for i in range(n)]
        ab = a.opt("anchor_abrg")
        return {"n": n, "radius": rb, "dia": d, "positions": pos, "y_bottom": y0 - emb,
                "y_top": y0 + 0.3,
                # Abrg is the NET bearing area (ACI 318 17.6.3): square plate side = sqrt(Abrg + pi d^2 / 4)
                "plate": math.sqrt(ab + math.pi * (d * 1000) ** 2 / 4) / 1000.0 if ab else None,
                "label": f"{n} M{a.v('anchor_dia'):.0f} bolts, embedment {emb * 1000:.0f} mm",
                "note": "projection above concrete drawn at 0.3 m (display only)"}

    out["anchors"] = part("anchors", anchors)

    # ---------------------------------------------------------- reinforcement
    def rebar(a: Acc) -> dict:
        """Bars as designed: ringwall hoops and verticals, footing bottom bars (radial), raft top and bottom meshes."""
        if not f:
            raise Missing(["foundation geometry"])
        c = a.v("cover") / 1000.0
        out_r: dict[str, Any] = {}
        if f["r_wall"] is not None:
            ri, ro = f["r_wall"]
            yb, yt = f["y_footing_top"], f["y_wall_top"]
            if method in ("ringwall", "piled_ringwall"):
                yb = f["y_found"]
            n = int(a.v("hoop_bar_count"))
            per_face = max(1, n // 2)
            hd = a.v("hoop_bar_dia") / 1000.0
            ys = [yb + c] if per_face == 1 else [yb + c + i * (yt - yb - 2 * c) / (per_face - 1) for i in range(per_face)]
            out_r["hoops"] = [{"r": r, "y": y, "dia": hd} for r in (ri + c, ro - c) for y in ys]
            vs = a.v("vert_spacing") / 1000.0
            vd = a.v("vert_bar_dia") / 1000.0
            faces = [{"r": r, "count": max(1, math.floor(2 * math.pi * r / vs))} for r in (ri + c + hd, ro - c - hd)]
            out_r["vertical"] = {"faces": faces, "dia": vd, "y0": f["y_found"] + c, "y1": yt - c,
                                 "label": f"T{a.v('vert_bar_dia'):.0f} @ {a.v('vert_spacing'):.0f} each face"}
            out_r["hoop_label"] = f"{n} T{a.v('hoop_bar_dia'):.0f} hoops ({per_face} each face)"
        if method in ("ringwall_strip", "piled_ringwall") and a.opt("bar_dia") and a.opt("spacing") \
                and f.get("footing") and method == "ringwall_strip":
            r0, r1 = f["footing"]
            bd = a.v("bar_dia") / 1000.0
            sp = a.v("spacing") / 1000.0
            rm = (r0 + r1) / 2
            out_r["footing_radial"] = {"r0": r0 + c, "r1": r1 - c, "y": f["y_found"] + c + bd / 2, "dia": bd,
                                       "count": max(4, math.floor(2 * math.pi * rm / sp)),
                                       "label": f"T{a.v('bar_dia'):.0f} @ {a.v('spacing'):.0f} bottom, radial"}
        if method in ("raft", "piled_raft"):
            Rr = f["raft_r"]
            yb, yt = f["y_found"], f["y_wall_top"]
            for face, dk, sk, y in (("bottom", "raft_bot_dia", "raft_bot_spacing", yb + c),
                                    ("top", "raft_top_dia", "raft_top_spacing", yt - c)):
                if not (a.opt(dk) and a.opt(sk)):
                    continue
                d = a.v(dk) / 1000.0
                sp = a.v(sk) / 1000.0
                R = Rr - c
                bars = []
                k = math.floor(R / sp)
                for i in range(-k, k + 1):
                    off = i * sp
                    half = math.sqrt(max(R * R - off * off, 0.0))
                    if half > 0.05:
                        bars.append([off, half])
                out_r[f"raft_{face}"] = {"y": y, "dia": d, "bars": bars, "y_second": y + (d if face == "bottom" else -d),
                                         "label": f"T{a.v(dk):.0f} @ {a.v(sk):.0f} {face}, each way"}
        if not out_r:
            raise Missing(["bar sizes and spacings"])
        return out_r

    out["rebar"] = part("reinforcement", rebar)

    # ---------------------------------------------------------- piles
    def piles(a: Acc) -> dict | None:
        if method not in ("piled_ringwall", "piled_raft") or not f:
            return None
        from .methods import raft_grid, ring_piles
        lay = raft_grid(a) if method == "piled_raft" else ring_piles(a)
        y_top = f["y_found"]
        return {"n": lay.n, "dia": a.v("pile_dia"), "positions": [[x, z] for x, z in lay.positions],
                "y_top": y_top, "y_bottom": y_top - a.v("pile_length")}

    out["piles"] = part("piles", piles)

    # ---------------------------------------------------------- ground
    def ground(a: Acc) -> dict:
        y_f = -a.v("pad_Df")
        kind = str(a.opt("soil_type") or "")
        layers = [{"name": "Topsoil / fill to founding level", "y0": y_f, "y1": 0.0, "compressible": False,
                   "kind": "fill"}] if y_f < 0 else []
        y = y_f
        rows = a.inp.soil_layers.rows or []
        for i, r in enumerate(rows):
            th = float(r["thickness_m"])
            comp = str(r.get("compressible", "0")).strip().lower() in ("1", "true", "yes", "y")
            name = str(r.get("name") or f"L{i + 1}")
            low = name.lower()
            k = ("soft clay" if comp else "clay") if "clay" in low else "sand" if "sand" in low else \
                "gravel" if "gravel" in low else "rock" if "rock" in low else ("soft clay" if comp else kind or "clay")
            layers.append({"name": name, "y0": y - th, "y1": y, "compressible": comp, "kind": k,
                           "thickness": th})
            y -= th
        depth = max(a.v("D") * 0.45, 8.0)
        if y > y_f - depth:
            layers.append({"name": "Soil below (not split into layers)" if rows else (f"Soil: {kind}" if kind else "Soil (values from the soil report)"),
                           "y0": y_f - depth, "y1": y, "compressible": False, "kind": "deeper" if (rows or not kind) else kind,
                           "thickness": y - (y_f - depth)})
        out_g = {"layers": layers, "gwt_y": -a.v("gwt_depth"), "extent_r": a.v("D") * 0.8,
                 "sbc_net": a.opt("sbc_net"), "basis": str(a.opt("sbc_basis") or "")}
        if str(a.opt("sbc_basis") or "") == "improved":
            comp = [l for l in layers if l["compressible"]]
            y_bot = min(l["y0"] for l in comp) if comp else y_f - min(depth, a.v("D") / 3)
            if a.opt("improve_depth"):
                y_bot = y_f - float(a.opt("improve_depth"))
            beyond = a.opt("improve_beyond")
            if beyond in (None, ""):
                r_out = max((r_["r_out"] for r_ in out["rings"]), default=a.v("D") / 2) + 1.0
            else:       # as on EPC drawings: measured from the outer edge of the footing concrete
                r_out = max((r_["r_out"] for r_ in out["rings"] if r_["kind"] == "concrete"),
                            default=a.v("D") / 2) + float(beyond)
            out_g["improved"] = {"r": r_out, "y0": y_bot, "y1": y_f, "sbc_net": a.opt("sbc_net")}
        return out_g

    out["ground"] = part("ground", ground)
    try:
        detail(out, inp)
    except Exception as e:                        # the model still draws without the extra measurements
        out["missing"].append({"part": "measurements", "inputs": [f"error: {e}"]})
    return out


TANK_LABELS = ("Tank dia", "Shell ht")


def _lv(y: float) -> str:
    return f"{'+' if y >= 0 else '−'}{abs(y):.3f}"


def detail(out: dict[str, Any], inp: DesignInput) -> None:
    """Every measurement of the model, grouped, with level marks and notes. All numbers come from the geometry
    already built (no new values): this only labels them."""
    dims: list[dict] = out["dims"]
    for d in dims:
        d.setdefault("group", "tank" if d["label"].startswith(TANK_LABELS) else "foundation")

    def add(label: str, a: list, b: list, group: str) -> None:
        dims.append({"label": label, "a": a, "b": b, "group": group})

    rings = {r["name"]: r for r in out["rings"]}
    ftg, wall, pcc, raft = rings.get("footing"), rings.get("ringwall"), rings.get("PCC"), rings.get("raft")
    shell = out.get("shell")
    R = shell["r"] if shell else None
    marks: list[dict] = [{"name": "Finished ground level (FGL)", "y": 0.0, "group": "levels"}]
    notes: list[dict] = []

    # ---- foundation
    if wall and ftg:
        inner = wall["r_in"] - ftg["r_in"]
        outer = ftg["r_out"] - wall["r_out"]
        y = ftg["y1"] - 0.15
        if inner > 0.005:
            add(f"Inner projection {inner:.2f} m", [ftg["r_in"], y, 0], [wall["r_in"], y, 0], "foundation")
        if outer > 0.005:
            add(f"Outer projection {outer:.2f} m", [wall["r_out"], y, 0], [ftg["r_out"], y, 0], "foundation")
        add(f"Footing outer dia {2 * ftg['r_out']:.2f} m", [-ftg["r_out"], ftg["y0"] - 0.55, 0],
            [ftg["r_out"], ftg["y0"] - 0.55, 0], "foundation")
        add(f"Footing inner dia {2 * ftg['r_in']:.2f} m", [-ftg["r_in"], ftg["y1"] + 0.35, 0],
            [ftg["r_in"], ftg["y1"] + 0.35, 0], "foundation")
    if wall:
        add(f"Ringwall inner dia {2 * wall['r_in']:.2f} m", [-wall["r_in"], wall["y1"] + 0.45, 0],
            [wall["r_in"], wall["y1"] + 0.45, 0], "foundation")
        add(f"Ringwall outer dia {2 * wall['r_out']:.2f} m", [-wall["r_out"], wall["y1"] + 0.75, 0],
            [wall["r_out"], wall["y1"] + 0.75, 0], "foundation")
        if wall["y1"] > 0:
            add(f"Top above ground {wall['y1']:.2f} m", [wall["r_in"] - 0.25, 0, 0], [wall["r_in"] - 0.25, wall["y1"], 0],
                "foundation")
        marks.append({"name": "Top of ringwall", "y": wall["y1"], "group": "levels"})
    if ftg:
        marks += [{"name": "Top of footing", "y": ftg["y1"], "group": "levels"},
                  {"name": "Underside of footing (founding level)", "y": ftg["y0"], "group": "levels"}]
    elif wall:
        marks.append({"name": "Underside of ringwall (founding level)", "y": wall["y0"], "group": "levels"})
    if raft:
        marks += [{"name": "Top of raft", "y": raft["y1"], "group": "levels"},
                  {"name": "Underside of raft (founding level)", "y": raft["y0"], "group": "levels"}]
    if pcc:
        t = pcc["y1"] - pcc["y0"]
        xo = pcc["r_out"] + 0.45
        add(f"PCC thk {t * 1000:.0f} mm", [xo, pcc["y0"], 0], [xo, pcc["y1"], 0], "foundation")
        base = ftg or raft or wall
        if base and pcc["r_out"] - base["r_out"] > 0.005:
            add(f"PCC projection {(pcc['r_out'] - base['r_out']) * 1000:.0f} mm", [base["r_out"], pcc["y0"] - 0.2, 0],
                [pcc["r_out"], pcc["y0"] - 0.2, 0], "foundation")
        marks.append({"name": "Bottom of PCC", "y": pcc["y0"], "group": "levels"})
    so = rings.get("soil over outer projection")
    if so:
        add(f"Soil over footing {so['y1'] - so['y0']:.2f} m", [so["r_out"] - 0.15, so["y0"], 0],
            [so["r_out"] - 0.15, so["y1"], 0], "foundation")
    pad = out.get("pad")
    if pad:
        add(f"Tank pad fill {pad['y1'] - pad['y0']:.2f} m deep", [pad["r_out"] * 0.55, pad["y0"], 0],
            [pad["r_out"] * 0.55, pad["y1"], 0], "foundation")

    # ---- anchors
    an = out.get("anchors")
    if an and an.get("n") and wall:
        rb, yt = an["radius"], an["y_top"]
        top_conc = wall["y1"]
        emb = top_conc - an["y_bottom"]
        add(f"Bolt circle dia {2 * rb:.3f} m", [-rb, yt + 0.25, 0], [rb, yt + 0.25, 0], "anchors")
        add(f"Embedment {emb * 1000:.0f} mm", [rb + 0.12, an["y_bottom"], 0], [rb + 0.12, top_conc, 0], "anchors")
        add(f"Edge to inner face {(rb - wall['r_in']) * 1000:.0f} mm", [wall["r_in"], top_conc + 0.06, 0],
            [rb, top_conc + 0.06, 0], "anchors")
        add(f"Edge to outer face {(wall['r_out'] - rb) * 1000:.0f} mm", [rb, top_conc + 0.06, 0],
            [wall["r_out"], top_conc + 0.06, 0], "anchors")
        if an.get("n"):
            arc = 2 * math.pi * rb / an["n"]
            notes.append({"text": f"{an['n']} bolts M{an['dia'] * 1000:.0f} @ {arc * 1000:.0f} mm along the bolt circle",
                          "at": [rb, yt + 0.5, 0.2], "group": "anchors"})
        if an.get("plate"):
            notes.append({"text": f"Head plate {an['plate'] * 1000:.0f} × {an['plate'] * 1000:.0f} mm",
                          "at": [rb, an["y_bottom"] - 0.12, 0.2], "group": "anchors"})

    # ---- reinforcement: labels and covers
    rb_ = out.get("rebar") or {}
    if rb_.get("hoops"):
        h = rb_["hoops"]
        rr = min(x["r"] for x in h)
        notes.append({"text": f"Hoops: {rb_.get('hoop_label', '')}", "at": [rr, max(x["y"] for x in h), 0.25], "group": "rebar"})
        if wall:
            c = rr - h[0]["dia"] / 2 - wall["r_in"]
            add(f"Clear cover to hoops {c * 1000:.0f} mm", [wall["r_in"], h[0]["y"], 0], [rr - h[0]["dia"] / 2, h[0]["y"], 0], "rebar")
    v = rb_.get("vertical")
    if v:
        notes.append({"text": f"Vertical bars {v.get('label', '')}", "at": [v["faces"][-1]["r"], (v["y0"] + v["y1"]) / 2, 0.25],
                      "group": "rebar"})
    fr = rb_.get("footing_radial")
    if fr and ftg:
        notes.append({"text": f"Footing bottom bars {fr['label']}", "at": [(fr["r0"] + fr["r1"]) / 2, fr["y"], 0.25], "group": "rebar"})
        c = fr["y"] - fr["dia"] / 2 - ftg["y0"]
        add(f"Clear bottom cover {c * 1000:.0f} mm", [fr["r1"] - 0.1, ftg["y0"], 0], [fr["r1"] - 0.1, fr["y"] - fr["dia"] / 2, 0], "rebar")
    for k, nm in (("raft_bottom", "Raft bottom mesh"), ("raft_top", "Raft top mesh")):
        m = rb_.get(k)
        if m:
            notes.append({"text": f"{nm} {m['label']} each way", "at": [raft["r_out"] * 0.5 if raft else 1.0, m["y"], 0.25],
                          "group": "rebar"})
            if k == "raft_bottom" and raft:
                c = m["y"] - m["dia"] / 2 - raft["y0"]
                add(f"Clear bottom cover {c * 1000:.0f} mm", [raft["r_out"] * 0.7, raft["y0"], 0],
                    [raft["r_out"] * 0.7, m["y"] - m["dia"] / 2, 0], "rebar")

    # ---- tank
    if shell:
        for c in shell["courses"]:
            notes.append({"text": f"Course {c['n']}: {c['y1'] - c['y0']:.2f} m high, {c['t_mm']:g} mm plate",
                          "at": [R, (c["y0"] + c["y1"]) / 2, 0.3], "group": "tank"})
        top = shell["courses"][-1]["y1"]
        marks.append({"name": "Top of shell", "y": top, "group": "levels"})
    liq = out.get("liquid")
    if liq and R:
        add(f"Liquid height {liq['y1'] - liq['y0']:.2f} m", [-R * 0.6, liq["y0"], 0], [-R * 0.6, liq["y1"], 0], "tank")
        marks.append({"name": "Maximum liquid level", "y": liq["y1"], "group": "levels"})
    bp = out.get("bottom_plate")
    if bp:
        notes.append({"text": f"Bottom plate {bp['t'] * 1000:.0f} mm, dia {2 * bp['r']:.2f} m",
                      "at": [-bp["r"] * 0.4, bp["y"] + 0.15, 0.3], "group": "tank"})

    # ---- piles
    pl = out.get("piles")
    if pl and pl.get("n"):
        x0 = pl["positions"][0][0] if pl["positions"] else 0.0
        add(f"Pile length {pl['y_top'] - pl['y_bottom']:.2f} m", [x0 + pl["dia"], pl["y_bottom"], 0],
            [x0 + pl["dia"], pl["y_top"], 0], "foundation")
        notes.append({"text": f"{pl['n']} piles dia {pl['dia'] * 1000:.0f} mm", "at": [x0, pl["y_bottom"] - 0.3, 0.2],
                      "group": "foundation"})
        marks.append({"name": "Pile toe", "y": pl["y_bottom"], "group": "levels"})

    # ---- ground
    gr = out.get("ground")
    if gr:
        ext = gr["extent_r"]
        for i, L in enumerate(gr["layers"]):
            add(f"{L['name']}: {L['y1'] - L['y0']:.2f} m", [-ext * 0.93, L["y0"], 0], [-ext * 0.93, L["y1"], 0], "ground")
        if gr["gwt_y"] < -0.005:
            add(f"Groundwater {-gr['gwt_y']:.2f} m below FGL", [ext * 0.85, 0, 0], [ext * 0.85, gr["gwt_y"], 0], "ground")
        marks.append({"name": "Groundwater level", "y": gr["gwt_y"], "group": "levels"})
        im = gr.get("improved")
        if im:
            add(f"Treated zone dia {2 * im['r']:.2f} m", [-im["r"], im["y0"] - 0.3, 0], [im["r"], im["y0"] - 0.3, 0], "ground")
            add(f"Treated depth {im['y1'] - im['y0']:.2f} m", [im["r"] + 0.3, im["y0"], 0], [im["r"] + 0.3, im["y1"], 0], "ground")
            base = ftg or raft or wall
            if base:
                add(f"Beyond foundation {im['r'] - base['r_out']:.2f} m", [base["r_out"], im["y0"] + 0.4, 0],
                    [im["r"], im["y0"] + 0.4, 0], "ground")
            marks.append({"name": "Bottom of treated zone", "y": im["y0"], "group": "levels"})

    seen, uniq = set(), []
    for m in sorted(marks, key=lambda m: -m["y"]):
        k = round(m["y"], 3)
        if k in seen:
            for u in uniq:
                if round(u["y"], 3) == k:
                    u["name"] += " / " + m["name"]
            continue
        seen.add(k)
        uniq.append({**m, "label": f"{_lv(m['y'])} m"})
    out["level_marks"] = uniq
    out["notes"] = notes
