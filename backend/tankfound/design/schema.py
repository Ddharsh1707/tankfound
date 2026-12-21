"""Input schema for a complete tank foundation design.

One list of field definitions drives three things: validation in the engine,
the web form (served at /design/schema) and the design-variable bounds used by
the suggestion engine. A field the engineer leaves empty is never defaulted:
every check that needs it becomes NOT_CHECKED.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal, Optional

Kind = Literal["positive", "nonneg", "any", "fraction", "int", "choice"]


@dataclass(frozen=True)
class FieldDef:
    key: str
    group: str
    label: str
    unit: str
    kind: Kind = "positive"
    help: str = ""
    choices: tuple[str, ...] = ()
    design_variable: bool = False          # may be changed by the suggestion engine
    bounds: Optional[tuple[float, float]] = None
    step: Optional[float] = None
    needs_source_if_not: Optional[float] = None  # e.g. increase factor != 1 needs a source


GROUPS = [
    ("tank", "Tank geometry and plates"),
    ("product", "Product and operating data"),
    ("vendor", "Vendor loads (from MDS / GA)"),
    ("seismic", "Seismic parameters (API 650 Annex E)"),
    ("wind", "Wind (IS 875 Part 3) - used when the vendor wind moment/shear is not given"),
    ("geotech", "Geotechnical data"),
    ("foundation", "Foundation geometry and materials"),
    ("ringwall", "Ringwall reinforcement"),
    ("anchors", "Anchor bolts"),
    ("quantities", "Quantity take-off"),
    ("cost", "Unit rates for the cost optimiser (optional)"),
    ("criteria", "Acceptance criteria and load factors"),
]

F = FieldDef
FIELDS: list[FieldDef] = [
    # tank
    F("D", "tank", "Tank diameter", "m"),
    F("H_shell", "tank", "Shell height", "m"),
    F("bottom_plate_dia", "tank", "Bottom plate diameter (outer)", "m"),
    F("bottom_plate_t", "tank", "Bottom plate thickness", "mm"),
    F("annular_t", "tank", "Annular (or bottom) plate thickness under shell, ta", "mm",
      help="Corroded thickness if required by the adopted edition"),
    F("annular_Fy", "tank", "Annular plate yield strength Fy", "MPa"),
    F("roof_type", "tank", "Roof type", "-", kind="choice", choices=("cone", "dome", "flat", "floating")),
    F("roof_slope", "tank", "Roof slope (rise / run)", "-", kind="nonneg", help="e.g. 1:16 = 0.0625"),
    F("roof_weight", "tank", "Roof weight incl. structure, Wr", "kN"),
    F("roof_cg", "tank", "Roof centre of gravity above shell base, Xr", "m"),
    F("steel_gamma", "tank", "Steel unit weight", "kN/m3"),
    F("E_steel", "tank", "Steel modulus E", "MPa"),
    # product
    F("HL", "product", "Maximum design liquid height", "m"),
    F("rho", "product", "Design liquid density", "kg/m3"),
    F("HL_hydro", "product", "Hydrotest water height", "m"),
    F("design_pressure", "product", "Design internal pressure", "kPa", kind="nonneg"),
    # vendor
    F("empty_t", "vendor", "Empty tank weight", "t"),
    F("operating_t", "vendor", "Operating weight", "t"),
    F("hydrotest_t", "vendor", "Hydrotest weight", "t"),
    F("wind_moment", "vendor", "Wind overturning moment at base", "kNm", kind="nonneg"),
    F("wind_shear", "vendor", "Wind base shear", "kN", kind="nonneg"),
    F("seismic_moment_vendor", "vendor", "Vendor seismic overturning moment", "kNm", kind="nonneg"),
    F("uplift_mds", "vendor", "Design uplift (MDS / tender)", "kN", kind="nonneg"),
    # seismic
    F("Ai", "seismic", "Impulsive acceleration coefficient Ai", "-", kind="nonneg",
      help="From the adopted spectrum (API Annex E or IS 1893 mapping)"),
    F("Ac", "seismic", "Convective acceleration coefficient Ac", "-", kind="nonneg"),
    F("Av", "seismic", "Vertical acceleration coefficient Av", "-", kind="nonneg"),
    F("Ci", "seismic", "Coefficient Ci (API Fig. E-1)", "-"),
    # wind
    F("Vb", "wind", "Basic wind speed Vb", "m/s"),
    F("k1", "wind", "Risk coefficient k1", "-"),
    F("k2", "wind", "Terrain and height factor k2 (at tank top)", "-", help="IS 875-3 Table 2 for the terrain category"),
    F("k3", "wind", "Topography factor k3", "-"),
    F("k4", "wind", "Importance factor for cyclonic region k4", "-"),
    F("Kd", "wind", "Wind directionality factor Kd", "-"),
    F("Ka", "wind", "Area averaging factor Ka", "-"),
    F("Kc", "wind", "Combination factor Kc", "-"),
    F("Cf", "wind", "Force coefficient Cf (circular shell)", "-"),
    # geotech
    F("sbc_net", "geotech", "Net allowable SBC (design)", "kPa"),
    F("sbc_basis", "geotech", "Basis of the design SBC", "-", kind="choice", choices=("natural", "improved"),
      help="natural: checked against IS 6403 from c, phi; improved: to be proven by plate load tests"),
    F("gamma_soil", "geotech", "Soil unit weight", "kN/m3"),
    F("gamma_sat", "geotech", "Saturated soil unit weight", "kN/m3"),
    F("cohesion", "geotech", "Cohesion c (founding stratum)", "kPa", kind="nonneg"),
    F("phi", "geotech", "Friction angle phi (founding stratum)", "deg", kind="nonneg"),
    F("shear_mode", "geotech", "Shear failure mode (IS 6403)", "-", kind="choice", choices=("general", "local")),
    F("fs_bearing", "geotech", "Factor of safety on ultimate bearing", "-"),
    F("Es", "geotech", "Elastic modulus for immediate settlement", "kPa"),
    F("nu", "geotech", "Poisson's ratio", "-", kind="fraction"),
    F("gwt_depth", "geotech", "Design groundwater depth below FGL", "m", kind="nonneg"),
    F("pad_Df", "geotech", "Tank pad founding depth below FGL", "m", kind="nonneg"),
    # foundation
    F("wall_t", "foundation", "Ringwall thickness", "m", design_variable=True, bounds=(0.3, 1.5), step=0.05),
    F("wall_h", "foundation", "Ringwall height above footing", "m"),
    F("footing_b", "foundation", "Footing width", "m", design_variable=True, bounds=(0.6, 8.0), step=0.05),
    F("footing_D", "foundation", "Footing thickness", "m", design_variable=True, bounds=(0.3, 2.0), step=0.05),
    F("inner_proj", "foundation", "Footing inner projection (tank side)", "m", kind="nonneg"),
    F("Df", "foundation", "Founding depth to underside of footing", "m"),
    F("soil_over_footing", "foundation", "Soil height over outer footing projection", "m", kind="nonneg",
      help="Inside the ring the pad fill is taken up to the top of the ringwall"),
    F("gamma_c", "foundation", "Concrete unit weight", "kN/m3"),
    F("fck", "foundation", "Concrete grade fck", "MPa"),
    F("fy", "foundation", "Reinforcement fy", "MPa"),
    F("cover", "foundation", "Clear cover (footing bottom)", "mm"),
    F("bar_dia", "foundation", "Footing bottom bar diameter", "mm", design_variable=True),
    F("spacing", "foundation", "Footing bottom bar spacing", "mm", design_variable=True),
    F("mu", "foundation", "Base friction coefficient", "-"),
    # ringwall reinforcement
    F("K_lateral", "ringwall", "Lateral pressure coefficient on ringwall (K0 or Ka)", "-"),
    F("rw_tension_basis", "ringwall", "Ringwall hoop design basis", "-", kind="choice",
      choices=("uncracked (IS 3370)", "cracked (steel only)"),
      help="uncracked: concrete direct tension limited per IS 3370; cracked: hoop steel carries all tension"),
    F("sigma_ct_allow", "ringwall", "Permissible direct tension in concrete (IS 3370)", "MPa"),
    F("hoop_bar_dia", "ringwall", "Hoop bar diameter", "mm", design_variable=True),
    F("hoop_bar_count", "ringwall", "Number of hoop bars (total, both faces)", "-", kind="int",
      design_variable=True, bounds=(4, 400), step=2),
    F("vert_bar_dia", "ringwall", "Vertical bar diameter (each face)", "mm", design_variable=True),
    F("vert_spacing", "ringwall", "Vertical bar spacing (each face)", "mm", design_variable=True),
    # anchors
    F("n_anchors", "anchors", "Number of anchor bolts (0 = unanchored)", "-", kind="int",
      design_variable=True, bounds=(0, 160), step=4),
    F("bolt_circle", "anchors", "Anchor bolt circle diameter", "m"),
    F("anchor_dia", "anchors", "Anchor bolt diameter", "mm"),
    F("anchor_embedment", "anchors", "Anchor embedment hef below top of ringwall", "m", design_variable=True,
      bounds=(0.3, 3.0), step=0.1),
    F("anchor_abrg", "anchors", "Anchor head / plate net bearing area Abrg", "mm2", design_variable=True,
      bounds=(500, 200000), step=2500),
    F("concrete_condition", "anchors", "Concrete condition at anchors (ACI 318)", "-", kind="choice",
      choices=("cracked", "uncracked")),
    F("anchor_allow", "anchors", "Allowable tension per anchor (steel, from bolt spec)", "kN"),
    # quantities
    F("pcc_t", "quantities", "PCC thickness", "m"),
    F("pcc_offset", "quantities", "PCC projection beyond footing (each side)", "m", kind="nonneg"),
    F("work_space", "quantities", "Excavation working space (each side)", "m", kind="nonneg"),
    F("dist_bar_dia", "quantities", "Footing distribution bar diameter", "mm"),
    F("dist_spacing", "quantities", "Footing distribution bar spacing", "mm"),
    F("lap_percent", "quantities", "Lap allowance on circumferential bars", "%", kind="nonneg"),
    # cost rates
    F("rate_rcc", "cost", "RCC incl. formwork", "per m3"),
    F("rate_pcc", "cost", "PCC", "per m3"),
    F("rate_excavation", "cost", "Excavation", "per m3"),
    F("rate_backfill", "cost", "Backfill", "per m3"),
    F("rate_steel", "cost", "Reinforcement", "per t"),
    F("rate_anchor", "cost", "Anchor bolt assembly", "each"),
    # criteria
    F("lf_static", "criteria", "Load factor DL+LL (IS 456)", "-"),
    F("lf_seismic", "criteria", "Load factor DL+LL+EL (IS 456)", "-"),
    F("lf_anchor", "criteria", "Load factor on anchor tension for ACI 318 strength checks", "-"),
    F("seismic_bearing_increase", "criteria", "Bearing capacity increase, seismic", "-", needs_source_if_not=1.0),
    F("hydro_bearing_increase", "criteria", "Bearing capacity increase, hydrotest", "-", needs_source_if_not=1.0),
    F("fs_overturning", "criteria", "Required overturning ratio (E.6.2.3)", "-"),
    F("fs_uplift", "criteria", "Required factor against uplift", "-"),
    F("fs_wind_sliding", "criteria", "Required factor against wind sliding (tank empty)", "-"),
    F("limit_centre", "criteria", "Settlement limit, centre", "mm"),
    F("limit_edge", "criteria", "Settlement limit, edge", "mm"),
    F("limit_diff", "criteria", "Centre-to-edge differential settlement limit", "mm"),
]

FIELD_BY_KEY = {f.key: f for f in FIELDS}

BAR_DIAS = (10.0, 12.0, 16.0, 20.0, 25.0, 32.0)
SPACINGS = (300.0, 250.0, 200.0, 175.0, 150.0, 125.0, 100.0, 75.0)

TABLES = {
    "shell_courses": {
        "label": "Shell courses (course 1 = bottom)",
        "columns": [("height_m", "Height", "m"), ("thickness_mm", "Thickness", "mm"),
                    ("ca_mm", "Corrosion allowance", "mm")],
    },
    "soil_layers": {
        "label": "Soil layers below the tank pad (top to bottom)",
        "columns": [("name", "Layer", ""), ("thickness_m", "Thickness", "m"),
                    ("gamma", "Unit weight", "kN/m3"), ("gamma_sat", "Saturated unit wt", "kN/m3"),
                    ("compressible", "Compressible (1/0)", ""), ("Cc", "Cc", "-"), ("Cr", "Cr", "-"),
                    ("e0", "e0", "-"), ("sigma_p", "Preconsolidation (blank = NC)", "kPa"),
                    ("Es", "Es (blank = use single Es)", "kPa"), ("nu", "Poisson's ratio", "-")],
    },
}


@dataclass(frozen=True)
class Method:
    key: str
    label: str
    supported: bool
    note: str


METHODS = [
    Method("ringwall_strip", "RCC ringwall with strip footing (inverted T)", True,
           "Full check set available."),
    Method("ringwall", "RCC ringwall without separate footing", False,
           "Planned: Phase 6 (treated as wall-only bearing strip)."),
    Method("raft", "RCC raft foundation", False, "Planned: raft bearing, flexure and punching."),
    Method("piled_ringwall", "Piled ringwall", False, "Planned: needs pile capacity inputs."),
    Method("piled_raft", "Piled raft", False, "Planned: needs pile capacity inputs."),
    Method("other", "Other (describe in notes)", False, "Engineer to define; no automatic checks."),
]


SEARCH_LIMITS = [
    # variable, which limit the engineer sets, default
    ("footing_b", "max", 8.0),
    ("footing_D", "max", 2.0),
    ("spacing", "min", 75.0),
    ("bar_dia", "max", 32.0),
    ("n_anchors", "max", 160.0),
    ("wall_t", "max", 1.2),
    ("hoop_bar_count", "max", 400.0),
    ("hoop_bar_dia", "max", 32.0),
    ("vert_spacing", "min", 100.0),
    ("vert_bar_dia", "max", 25.0),
    ("anchor_embedment", "max", 2.0),
    ("anchor_abrg", "max", 60000.0),
]


def schema_dict() -> dict:
    return {
        "search_limits": [{"key": k, "label": FIELD_BY_KEY[k].label, "unit": FIELD_BY_KEY[k].unit,
                           "which": w, "default": d} for k, w, d in SEARCH_LIMITS],
        "groups": [{"key": k, "label": l} for k, l in GROUPS],
        "fields": [{k: v for k, v in asdict(f).items()} for f in FIELDS],
        "tables": {k: {"label": t["label"], "columns": [{"key": c[0], "label": c[1], "unit": c[2]}
                                                          for c in t["columns"]]}
                   for k, t in TABLES.items()},
        "methods": [asdict(m) for m in METHODS],
    }
