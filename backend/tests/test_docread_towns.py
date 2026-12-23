"""Document reader and the all-India town table."""
import io

import openpyxl
import pytest

from tankfound.docread import read_document
from tankfound.design.quickstart import build, find_town, towns


def _xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_reads_labelled_values_with_units_and_source():
    data = _xlsx([["Inner diameter of the tank shell", "D", "=", 27.0, "m"],
                  ["Height of the tank", "H", "=", 20.0, "m"],
                  ["Empty Weight OF Tank", "Td", "=", "2570.22", "KN"],
                  ["Safe Bearing Capacity", "=", 15.3, "t/m2"],
                  ["Modulus of Elasticity of soil", "Es", "=", 20.0, "MPa"],
                  ["Design Uplift Pressure", "(1+(10.2*18))*1000", "=", 177250, "N/m"],
                  ["Basic wind speed", "Vb", "=", 44, "m/s"],
                  ["Seismic Zone factor", "=", "III"]])
    r = read_document("vendor.xlsx", data)
    got = {f["key"]: f for f in r["found"]}
    assert got["D"]["value"] == 27.0 and got["D"]["where"].endswith("A1")
    assert got["empty_t"]["value"] == pytest.approx(2570.22 / 9.80665, rel=1e-4) and "kN to t" in got["empty_t"]["note"]
    assert got["sbc"]["value"] == pytest.approx(15.3 * 9.80665, rel=1e-4)
    assert got["es"]["value"] == 20000.0 and got["vb"]["value"] == 44 and got["zone"]["value"] == "III"
    assert "uplift" not in got                       # a number inside a formula is never taken


def test_unreadable_and_empty_documents_say_so():
    assert not read_document("scan.pdf", b"not a pdf")["ok"]
    assert not read_document("empty.txt", b"   \n")["ok"]


def test_all_towns_have_state_and_zone():
    t = towns()
    assert len(t) > 7000
    assert all(x["s"] for x in t) and sum(1 for x in t if x.get("z")) >= len(t) - 2
    b = find_town("Bharuch, Gujarat")
    assert b and b["z"] == "III" and b["vb"] == "est"
    inp, tab, notes = build({"city": "Bharuch, Gujarat", "D": 15, "H": 12, "soil": "Medium sand"})
    vb = next(r for r in tab if r["key"] == "Vb")
    assert vb["basis"].startswith("ESTIMATE") and any("confirm" in n for n in notes)
    from tankfound.design.run import screening
    assert any(x["id"] == "SITE-WIND" and x["needed"] for x in screening(inp))


def test_code_list_towns_keep_code_values():
    for name, z, vb in (("Mumbai", "III", 44), ("Delhi", "IV", 50), ("Bhuj", "V", 50)):
        _, tab, _ = build({"city": name, "D": 10, "H": 8, "soil": "Medium sand"})
        v = {r["key"]: (r["value"], r["basis"]) for r in tab}
        assert v["seismic_zone"][0] == z and "list" in v["seismic_zone"][1]
        assert v["Vb"][0] == vb and "Annex A" in v["Vb"][1]
