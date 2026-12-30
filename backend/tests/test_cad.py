"""AutoCAD drawing (DXF R12): well-formed, real size, every key dimension present."""
import json
from pathlib import Path

import pytest

from tankfound.design.run import DesignInput
from tankfound.report.cad import build_dxf

P = Path(__file__).resolve().parents[1] / "tankfound/design/presets"


def _dxf(name):
    return build_dxf(DesignInput.model_validate(json.loads((P / f"{name}.json").read_text()))).decode("ascii")


def _pairs(txt):
    lines = txt.split("\n")
    assert lines[-1] == ""
    lines = lines[:-1]
    assert len(lines) % 2 == 0
    out = []
    for i in range(0, len(lines), 2):
        code = int(lines[i])                      # every group code is an integer
        out.append((code, lines[i + 1]))
    return out


@pytest.mark.parametrize("name", ["112_TT_CR_019CD_workbook_rev00_improved", "112_TT_CR_019CD_trial_raft"])
def test_dxf_well_formed(name):
    pr = _pairs(_dxf(name))
    assert pr[0] == (0, "SECTION") and pr[-1] == (0, "EOF")
    assert (1, "AC1009") in pr
    sections = [v for c, v in pr if c == 2 and pr[pr.index((c, v)) - 1] == (0, "SECTION")]
    assert {"HEADER", "TABLES", "ENTITIES"} <= set(sections)
    kinds = {v for c, v in pr if c == 0}
    assert {"LINE", "CIRCLE", "TEXT", "POLYLINE", "VERTEX", "SEQEND"} <= kinds


def test_dxf_has_exact_dimensions():
    """Ringwall designs: the three-sheet EPC set, with the design's own sizes on it."""
    txt = _dxf("112_TT_CR_019CD_workbook_rev00_improved")
    texts = {v for c, v in _pairs(txt) if c == 1}
    for want in ("26300 RING WALL ID", "27700 RING WALL OD", "24750 FOOTING ID", "27000 C/C RING WALL",
                 "28950 FOOTING OD", "700 THK RING WALL", "FOOTING 2100 WIDE x 600 THK", "%%c31100",
                 "%%c27206 (BCD)", "64 - M48 ANCHOR BOLTS", "FOUNDATION PLAN", "ANCHOR BOLT PLAN", "SECTION 1-1",
                 "DETAIL-A", "SECTION 2-2", "BAR SCHEDULE", "1 OF 3", "2 OF 3", "3 OF 3", "775", "600", "2100",
                 "+1.700", "(T.O.C)", "(B.O.F)", "BILL OF QUANTITIES", "TOTAL (LAPS AND WASTAGE NOT INCLUDED)"):
        assert want in texts, want


def test_dxf_sheet_details_from_user():
    """Title block, elevations, coordinates and notes are printed exactly as the user typed them."""
    d = json.loads((P / "112_TT_CR_019CD_workbook_rev00_improved.json").read_text())
    d["meta"]["drawing"] = {"client": "Client Co", "doc_no": "DOC-123", "fgl_el": 99.7, "hpp_el": 99.9, "slope": "1:100",
                            "coordinates": [{"tank": "T-1", "N": 31.674, "E": 206.227}], "notes": ["my own note"],
                            "n_tanks": 2}
    from tankfound.report.cad import build_dxf as b
    texts = {v for c, v in _pairs(b(DesignInput.model_validate(d)).decode("ascii")) if c == 1}
    for want in ("CLIENT CO", "DOC-123", "EL.101.400", "EL.99.700", "EL.99.900", "(H.P.P LVL)", "SLOPE 1:100 (TYP.)",
                 "T-1", "31.674", "206.227", "MY OWN NOTE", "QTY FOR 2 TANKS"):
        assert want in texts, want


def test_dxf_model_space_real_size():
    """Methods without a ringwall keep the real-size model-space drawings."""
    txt = _dxf("112_TT_CR_019CD_trial_raft")
    texts = {v for c, v in _pairs(txt) if c == 1}
    assert "TF-01" in texts and "TF-02" in texts
    from tankfound.report.cad import build_dxf_model
    inp = DesignInput.model_validate(json.loads((P / "112_TT_CR_019CD_workbook_rev00_improved.json").read_text()))
    pr = _pairs(build_dxf_model(inp).decode("ascii"))
    radii = [float(pr[i + 5][1]) for i, (c, v) in enumerate(pr) if (c, v) == (0, "CIRCLE") and pr[i + 1][1] == "CONCRETE"]
    assert any(abs(r - 13850) < 0.01 for r in radii)


def test_sheet_pdf_same_sheets():
    from tankfound.report.sheetset import build_sheet_pdf
    from pypdf import PdfReader
    import io
    inp = DesignInput.model_validate(json.loads((P / "112_TT_CR_019CD_workbook_rev00_improved.json").read_text()))
    r = PdfReader(io.BytesIO(build_sheet_pdf(inp)))
    assert len(r.pages) == 3
    t = r.pages[0].extract_text()
    assert "FOUNDATION PLAN" in t and "27700 RING WALL OD" in t


def test_treated_zone_inputs():
    d = json.loads((P / "112_TT_CR_019CD_workbook_rev00_improved.json").read_text())
    d["values"]["improve_beyond"] = {"value": 2.0, "source": "drawing note 16"}
    d["values"]["improve_depth"] = {"value": 3.5, "source": "section 1-1"}
    from tankfound.design.geometry import geometry
    im = geometry(DesignInput.model_validate(d))["ground"]["improved"]
    assert abs(im["r"] - (14.475 + 2.0)) < 1e-6 and abs((im["y1"] - im["y0"]) - 3.5) < 1e-6


def test_dxf_opens_in_ezdxf():
    ezdxf = pytest.importorskip("ezdxf")
    import io
    from ezdxf import recover
    import tempfile, os
    with tempfile.NamedTemporaryFile("w", suffix=".dxf", delete=False) as f:
        f.write(_dxf("112_TT_CR_019CD_workbook_rev00_improved"))
    try:
        doc, aud = recover.readfile(f.name)
        assert not aud.has_errors and len(doc.modelspace()) > 300
    finally:
        os.unlink(f.name)


def test_dxf_zip_for_claude_downloads():
    import io
    import zipfile
    from tankfound.report.cad import build_dxf_zip
    inp = DesignInput.model_validate(json.loads((P / "112_TT_CR_019CD_workbook_rev00_improved.json").read_text()))
    z = zipfile.ZipFile(io.BytesIO(build_dxf_zip(inp)))
    names = z.namelist()
    dxf = [n for n in names if n.endswith(".dxf")]
    assert len(dxf) == 1 and "README.txt" in names
    assert z.read(dxf[0]).decode("ascii") == build_dxf(inp).decode("ascii")
