from fastapi.testclient import TestClient

from tankfound.api.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_clauses_listed_with_verification_flag():
    cs = client.get("/clauses").json()
    assert any(c["key"] == "API650.E.6.2.1.1.1" and c["verified"] is False for c in cs)


def test_footing_endpoint_returns_traceable_steps():
    r = client.post("/calc/footing", json=dict(width_m=2.25, thickness_m=0.5, wall_thickness_m=0.6,
                                               p_net_kPa=134.25, fck=25, fy=500, cover_mm=75,
                                               bar_dia_mm=12, spacing_mm=150))
    assert r.status_code == 200
    flex = r.json()[0]
    assert flex["status"] in ("PASS", "REVIEW") and flex["steps"]


def test_negative_dimension_rejected():
    r = client.post("/calc/footing", json=dict(width_m=-2.25, thickness_m=0.5, wall_thickness_m=0.6,
                                               p_net_kPa=134, fck=25, fy=500, cover_mm=75,
                                               bar_dia_mm=12, spacing_mm=150))
    assert r.status_code == 422


def test_bearing_conflict_flagged():
    r = client.post("/calc/bearing", json=dict(B=2.25, Df=1.0, gamma=18, c=0.43, phi_deg=6,
                                               mode="general", adopted_net_sbc=150)).json()
    assert r["sbc_support_check"]["status"] == "FAIL"
