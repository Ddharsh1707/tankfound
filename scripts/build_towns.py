"""Build backend/tankfound/design/data/towns.json: every Indian town in GeoNames (population >= 500) with
state, coordinates, seismic zone and basic wind speed, each with its basis.

Zone: IS 1893 (Part 1):2016 town list when listed; otherwise the digitised IS 1893 zone map
(scripts/is1893_zones_source.geojson), taking the highest zone within 30 km of the town and the highest zone of any
listed town within 50 km (conservative near zone boundaries).
Wind: IS 875 (Part 3):2015 Annex A (Amd 2) when listed; otherwise the highest Vb of listed towns within 150 km,
flagged as an estimate to be confirmed on IS 875 Fig. 1. Run: python3 scripts/build_towns.py"""
import json, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
import geonamescache
from shapely.geometry import shape, Point
from shapely.ops import unary_union
from shapely.prepared import prep
from towns_common import STATES, key, ascii_name
from tankfound.design.quickstart import CITIES

ORDER = ["II", "III", "IV", "V"]
ZN = {"2": "II", "3": "III", "4": "IV", "5": "V"}
g = json.load(open(Path(__file__).parent / "is1893_zones_source.geojson"))
zones = {z: unary_union([shape(f["geometry"]) for f in g["features"] if ZN[f["properties"]["Name"]] == z]) for z in ORDER}
buf = {z: prep(zones[z].buffer(30 / 111.0)) for z in ORDER}
gc = geonamescache.GeonamesCache(min_city_population=500)
IN = [x for x in gc.get_cities().values() if x["countrycode"] == "IN"]


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def find(name, state):
    ks = {key(name.split(" (")[0])} | ({key(name.split("(")[1].rstrip(")"))} if "(" in name else set())
    for a in CITIES.get(name, {}).get("aliases", []):
        ks.add(key(a))
    c = [x for x in IN if key(x["name"]) in ks and STATES.get(x["admin1code"]) == state]
    return max(c, key=lambda x: x["population"]) if c else None


listed = []
for k, v in CITIES.items():
    t = find(k, v["state"])
    if t:
        listed.append({"name": k, "lat": t["latitude"], "lon": t["longitude"], **v})


def zone_at(lat, lon, exclude=None):
    pt = Point(lon, lat)
    zs = [z for z in ORDER if buf[z].contains(pt)]
    z_map = max(zs, key=ORDER.index) if zs else min(ORDER, key=lambda z: zones[z].distance(pt))
    near = [t for t in listed if t["name"] != exclude and "zone" in t and km((lat, lon), (t["lat"], t["lon"])) <= 50]
    z_list = max((t["zone"] for t in near), key=ORDER.index) if near else None
    z = max([z_map] + ([z_list] if z_list else []), key=ORDER.index)
    return z, z_map, z_list


def vb_at(lat, lon, exclude=None):
    """Estimate only: highest Vb of IS 875 Annex A towns within 300 km (the nearest three are kept as hints)."""
    near = sorted(((km((lat, lon), (t["lat"], t["lon"])), t) for t in listed if "vb" in t and t["name"] != exclude),
                  key=lambda x: x[0])
    within = [(d, t) for d, t in near if d <= 300]
    if not within:
        return None, near[:3]
    return max(t["vb"] for d, t in within), near[:3]


if __name__ == "__main__":
    out = []
    for x in IN:
        st = STATES.get(x["admin1code"], "")
        name = x["name"]
        rec = {"n": name, "a": ascii_name(name), "s": st, "la": round(x["latitude"], 4), "lo": round(x["longitude"], 4),
               "p": x["population"]}
        lt = next((t for t in listed if t["state"] == st and key(t["name"].split(" (")[0]) == key(name)
                   and abs(t["lat"] - x["latitude"]) < 0.01), None)
        if lt and "zone" in lt:
            rec["z"], rec["zb"] = lt["zone"], "list"
        else:
            z, zm, zl = zone_at(x["latitude"], x["longitude"])
            rec["z"], rec["zb"] = z, "map" if (zl is None or ORDER.index(zm) >= ORDER.index(zl)) else "near"
        if lt and "vb" in lt:
            rec["v"], rec["vb"] = lt["vb"], "list"
        else:
            v, near = vb_at(x["latitude"], x["longitude"])
            rec["h"] = [[t["name"], t["vb"], round(d)] for d, t in near]          # nearest listed towns (hints)
            if v is not None:
                rec["v"], rec["vb"] = v, "est"
        out.append(rec)
    # code-listed towns that GeoNames lacks keep their list values (no coordinates)
    have = {(r["s"], key(r["n"])) for r in out}
    for k, v in CITIES.items():
        if (v["state"], key(k.split(" (")[0])) not in have:
            out.append({"n": k, "a": ascii_name(k), "s": v["state"], "p": 0, **({"z": v["zone"], "zb": "list"} if "zone" in v else {}),
                        **({"v": v["vb"], "vb": "list"} if "vb" in v else {})})
    out.sort(key=lambda r: -r["p"])
    p = Path(__file__).parents[1] / "backend/tankfound/design/data/towns.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    print(len(out), "towns ->", p, round(p.stat().st_size / 1e6, 2), "MB")
