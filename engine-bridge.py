import json, math, importlib.resources
from tankfound.design.run import DesignInput, run_design
from tankfound.design import schema as _schema
from tankfound.design.suggest import suggest, auto_design
from tankfound.design.optimise import optimise
from tankfound.design.geometry import geometry

def _clean(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o

def presets():
    out = []
    root = importlib.resources.files("tankfound.design") / "presets"
    for p in sorted(root.iterdir(), key=lambda x: x.name):
        if p.name.endswith(".json"):
            d = json.loads(p.read_text())
            d["key"] = p.name[:-5]
            out.append(d)
    return out

def call(op, payload, extra):
    inp = DesignInput(**json.loads(payload)) if payload and op not in ("quickstart", "read_document", "rebuild", "redesign") else None
    ex = json.loads(extra) if extra else {}
    if op == "schema": r = _schema.schema_dict()
    elif op == "presets": r = presets()
    elif op == "run": r = run_design(inp)
    elif op == "suggest": r = suggest(inp)
    elif op == "explain_note":
        from tankfound.design.explanation import apply as _explain
        r = _explain(inp, ex.get("cause", ""), ex.get("text", ""))
    elif op == "calcsheet":
        from tankfound.design.calcsheet import build as _calcsheet
        r = _calcsheet(inp)
    elif op == "auto": r = auto_design(inp)
    elif op == "geometry": r = geometry(inp)
    elif op == "optimise": r = optimise(inp, ex.get("objective", "cost"))
    elif op == "improvement_guide":
        from tankfound.design.improvement import guide
        r = guide(inp, ex.get("improvement") or {})
    elif op == "price":
        from tankfound.design.costing import price
        r = price(inp)
    elif op == "site":
        from tankfound.design.site import site_defaults
        r = site_defaults(ex["params"], ex.get("D"), ex.get("HL"), ex.get("H"))
    elif op == "read_document":
        from tankfound.docread import read_document_b64
        d = json.loads(payload)
        r = read_document_b64(d["name"], d["b64"])
    elif op == "quickstart":
        from tankfound.design.quickstart import quickstart
        r = quickstart(json.loads(payload), ex.get("objective", "cost"))
    elif op == "rebuild":
        from tankfound.design.quickstart import rebuild
        d = json.loads(payload)
        r = rebuild(d["answers"], d["overrides"])
    elif op == "redesign":
        from tankfound.design.quickstart import redesign
        d = json.loads(payload)
        r = redesign(d["answers"], d["overrides"], None, d.get("reserve"))
    elif op == "advise":
        from tankfound.design.advisor import advise
        r = advise(inp, ex.get("top_above_fgl"), ex.get("objective", "cost"))
    elif op == "hash":
        from tankfound.report.pdf import input_hash
        r = input_hash(inp)
    else: raise ValueError("unknown op " + op)
    return json.dumps(_clean(r))

def report(kind, payload):
    inp = DesignInput(**json.loads(payload))
    if kind == "pdf":
        from tankfound.report.pdf import build_report
        return build_report(inp)
    if kind == "dxf":
        from tankfound.report.cad import build_dxf
        return build_dxf(inp)
    if kind == "sheetspdf":
        from tankfound.report.sheetset import build_sheet_pdf, supported
        if not supported(inp):
            raise ValueError("Drawing sheets are made for ringwall foundations; use the DXF.")
        return build_sheet_pdf(inp)
    if kind == "calcpdf":
        if inp.meta.method != "ringwall_strip":
            raise ValueError("The calculation sheet format is made for a ringwall with footing.")
        from tankfound.report.calcsheet_pdf import build_calcsheet_pdf
        return build_calcsheet_pdf(inp)
    if kind == "dxfzip":
        from tankfound.report.cad import build_dxf_zip
        return build_dxf_zip(inp)
    from tankfound.report.excel import build_workbook
    return build_workbook(inp)
