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
    txt = _dxf("112_TT_CR_019CD_workbook_rev00_improved")
    texts = {v for c, v in _pairs(txt) if c == 1}
    for want in ("%%c27000 TANK", "%%c27700 RINGWALL OUTER", "%%c26300 RINGWALL INNER", "%%c28950 FOOTING OUTER",
                 "%%c27206 BOLT CIRCLE", "%%c31100 TREATED ZONE", "775", "700", "625", "2100", "600", "500",
                 "+1.700  TOP OF RINGWALL", "TF-01", "TF-02", "TF-03", "TF-04"):
        assert want in texts, want
    # the ringwall outer circle is at true size (radius 13850 mm)
    pr = _pairs(txt)
    radii = [float(pr[i + 5][1]) for i, (c, v) in enumerate(pr) if (c, v) == (0, "CIRCLE") and pr[i + 1][1] == "CONCRETE"]
    assert any(abs(r - 13850) < 0.01 for r in radii)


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
