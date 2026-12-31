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
    methods: tuple[str, ...] = ()          # foundation methods that use this field (empty = all)


GROUPS = [
    ("tank", "Tank geometry and plates"),
    ("product", "Product and operating data"),
    ("vendor", "Vendor loads (from MDS / GA)"),
    ("seismic", "Seismic parameters (API 650 Annex E)"),
    ("wind", "Wind (IS 875 Part 3) - used when the vendor wind moment/shear is not given"),
    ("geotech", "Geotechnical data"),
    ("foundation", "Foundation geometry and materials"),
    ("raft", "RCC raft"),
    ("piles", "Piles (capacities from the geotechnical report / pile load tests)"),
    ("ringbeam", "Ringwall spanning between piles"),
    ("ringwall", "Ringwall reinforcement"),
    ("anchors", "Anchor bolts"),
    ("quantities", "Quantity take-off"),
    ("cost", "Unit rates for the cost optimiser (optional)"),
    ("criteria", "Acceptance criteria and load factors"),
]

F = FieldDef
STRIP = ("ringwall_strip",)
WALL = ("ringwall_strip", "ringwall", "piled_ringwall")
RAFTS = ("raft", "piled_raft")
PILED = ("piled_ringwall", "piled_raft")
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
    F("roof_plate_t", "tank", "Roof plate thickness", "mm", kind="nonneg"),
    F("crown_dia", "tank", "Clear diameter at the top for the crown plate", "m", kind="nonneg"),
    F("shell_ca", "tank", "Corrosion allowance for the shell (all courses)", "mm", kind="nonneg"),
    F("bottom_weight", "vendor", "Weight of bottom plate (vendor)", "kN", kind="nonneg",
      help="Empty: worked out from the bottom plate diameter and thickness"),
    F("gamma_w", "product", "Unit weight of water", "kN/m3", help="Empty: 9.81 (1000 kg/m3 x g)"),
    F("backfill_phi", "geotech", "Internal friction angle of the backfill (for K0 = 1 - sin phi)", "deg", kind="nonneg"),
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
    F("seismic_shear_vendor", "vendor", "Vendor seismic base shear", "kN", kind="nonneg",
      help="The higher of this and the API 650 base shear is used"),
    F("uplift_mds", "vendor", "Design uplift (MDS / tender)", "kN", kind="nonneg"),
    F("uplift_vendor", "vendor", "Total uplift force as per vendor report", "kN", kind="nonneg"),
    # seismic
    F("Ai", "seismic", "Impulsive acceleration coefficient Ai", "-", kind="nonneg",
      help="From the adopted spectrum (API Annex E or IS 1893 mapping)"),
    F("Ac", "seismic", "Convective acceleration coefficient Ac", "-", kind="nonneg"),
    F("Av", "seismic", "Vertical acceleration coefficient Av", "-", kind="nonneg"),
    F("Ci", "seismic", "Coefficient Ci (API Fig. E-1)", "-"),
    F("seis_Z", "seismic", "Seismic zone factor Z (IS 1893-1 Table 3)", "-", kind="nonneg"),
    F("seis_I", "seismic", "Importance factor I", "-", kind="nonneg"),
    F("seis_Rwi", "seismic", "Force reduction factor, impulsive Rwi (API Table E-4)", "-", kind="nonneg"),
    F("seis_Rwc", "seismic", "Force reduction factor, convective Rwc (API Table E-4)", "-", kind="nonneg"),
    F("seis_Q", "seismic", "Scaling factor Q, MCE to design (API E.4.6.1)", "-", kind="nonneg"),
    F("seis_K", "seismic", "Damping adjustment K, 5% to 0.5% (API E.4.6.1)", "-", kind="nonneg"),
    F("seis_TL", "seismic", "Long-period transition TL (API E.4.6.1)", "s", kind="nonneg"),
    F("seis_Fa", "seismic", "Site coefficient Fa (API Table E-1)", "-", kind="nonneg"),
    F("seis_Fv", "seismic", "Site coefficient Fv (API Table E-2)", "-", kind="nonneg"),
    F("seis_So_f", "seismic", "Sa/g at T = 0 (So = this x Sp)", "-", kind="nonneg"),
    F("seis_Ss_f", "seismic", "Sa/g at T = 0.2 s (Ss = this x Sp)", "-", kind="nonneg"),
    F("seis_S1_f", "seismic", "Sa/g at T = 1 s (S1 = this x Sp)", "-", kind="nonneg"),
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
    F("plt_sbc", "geotech", "Net SBC proven by plate load tests on the improved ground (IS 1888)", "kPa"),
    F("liq_fs", "geotech", "Lowest factor of safety against liquefaction from the site study (IS 1893 Annex F)", "-"),
    F("liq_fs_req", "geotech", "Required factor of safety against liquefaction", "-"),
    F("seismic_zone", "seismic", "Seismic zone (IS 1893)", "-", kind="choice", choices=("II", "III", "IV", "V")),
    F("soil_type", "geotech", "Soil type at founding level (for the drawing)", "-", kind="choice",
      choices=("clay", "soft clay", "sand", "gravel", "rock", "fill")),
    F("sbc_basis", "geotech", "Basis of the design SBC", "-", kind="choice", choices=("natural", "soil report", "improved", "presumptive (IS 1904)"),
      help="natural: checked against IS 6403 from c, phi; soil report: the report's SBC (IS 6403 cross-check when c, "
           "phi are given); improved: to be proven by plate load tests; "
           "presumptive: IS 1904 Table 1 or report value, to be confirmed by soil investigation"),
    F("improve_beyond", "geotech", "Treated ground: extent beyond the outer edge of the footing", "m", kind="nonneg",
      help="Improved ground only. Empty: 1.0 m. e.g. 2.0 m"),
    F("improve_depth", "geotech", "Treated ground: thickness below founding level", "m",
      help="Improved ground only. Empty: to the bottom of the compressible layers (or D/3). e.g. 3.5 m WMM"),
    F("gamma_soil", "geotech", "Soil unit weight", "kN/m3"),
    F("gamma_sat", "geotech", "Saturated soil unit weight", "kN/m3"),
    F("cohesion", "geotech", "Cohesion c (founding stratum)", "kPa", kind="nonneg"),
    F("phi", "geotech", "Friction angle phi (founding stratum)", "deg", kind="nonneg"),
    F("shear_mode", "geotech", "Shear failure mode (IS 6403)", "-", kind="choice", choices=("general", "local")),
    F("fs_bearing", "geotech", "Factor of safety on ultimate bearing", "-"),
    F("Es", "geotech", "Elastic modulus for immediate settlement", "kPa"),
    F("nu", "geotech", "Poisson's ratio", "-", kind="fraction"),
    F("gwt_depth", "geotech", "Design groundwater depth below FGL", "m", kind="nonneg"),
    F("pad_Df", "geotech", "Tank pad founding depth below FGL", "m", kind="nonneg", methods=("ringwall_strip", "ringwall", "raft", "piled_ringwall")),
    # foundation
    F("wall_t", "foundation", "Ringwall thickness", "m", design_variable=True, bounds=(0.3, 1.5), step=0.05, methods=WALL),
    F("wall_h", "foundation", "Ringwall height above footing (full ringwall depth if no footing)", "m", methods=WALL),
    F("footing_b", "foundation", "Footing width", "m", design_variable=True, bounds=(0.6, 8.0), step=0.05, methods=STRIP),
    F("footing_D", "foundation", "Footing thickness", "m", design_variable=True, bounds=(0.3, 2.0), step=0.05, methods=STRIP),
    F("inner_proj", "foundation", "Footing inner projection (tank side)", "m", kind="nonneg", methods=STRIP),
    F("Df", "foundation", "Founding depth to underside of footing (or of ringwall)", "m", methods=WALL),
    F("wall_h_above", "foundation", "Ringwall height above ground (FGL to top of wall)", "m",
      help="With the depth below ground, sets the ringwall height and the founding depth", methods=WALL),
    F("wall_h_below", "foundation", "Ringwall depth below ground (FGL to top of footing, or to the wall base)", "m",
      kind="nonneg", help="Soil stands at this height on both sides of the wall", methods=WALL),
    F("soil_over_footing", "foundation", "Soil height over outer footing projection", "m", kind="nonneg",
      help="Taken from the geometry (founding depth minus footing thickness); inside the ring the pad fill is taken up to the top of the ringwall", methods=STRIP),
    F("gamma_c", "foundation", "Concrete unit weight", "kN/m3"),
    F("fck", "foundation", "Concrete grade fck", "MPa"),
    F("fy", "foundation", "Reinforcement fy", "MPa"),
    F("cover", "foundation", "Clear cover (footing bottom)", "mm"),
    F("bar_dia", "foundation", "Footing bottom bar diameter", "mm", design_variable=True, methods=STRIP),
    F("spacing", "foundation", "Footing bottom bar spacing", "mm", design_variable=True, methods=STRIP),
    F("mu", "foundation", "Base friction coefficient", "-"),
    # raft
    F("raft_proj", "raft", "Raft projection beyond the shell", "m", design_variable=True, bounds=(0.3, 3.0), step=0.05,
      methods=RAFTS),
    F("raft_t", "raft", "Raft thickness", "m", design_variable=True, bounds=(0.3, 2.5), step=0.05, methods=RAFTS),
    F("raft_Df", "raft", "Founding depth to underside of raft below FGL", "m", kind="nonneg", methods=RAFTS),
    F("raft_model", "raft", "Raft analysis model", "-", kind="choice",
      choices=("flexible (Winkler)", "rigid (IS 2950)"), methods=("raft",),
      help="flexible: plate on springs (needs ks); rigid: uniform contact pressure (conservative for large tanks)"),
    F("ks", "raft", "Modulus of subgrade reaction ks (from geotech)", "kN/m3", methods=("raft",)),
    F("nu_c", "raft", "Poisson's ratio of concrete", "-", kind="fraction", methods=("raft",)),
    F("raft_bot_dia", "raft", "Raft bottom bar diameter (each way)", "mm", design_variable=True, methods=RAFTS),
    F("raft_bot_spacing", "raft", "Raft bottom bar spacing", "mm", design_variable=True, methods=RAFTS),
    F("raft_top_dia", "raft", "Raft top bar diameter (each way)", "mm", design_variable=True, methods=RAFTS),
    F("raft_top_spacing", "raft", "Raft top bar spacing", "mm", design_variable=True, methods=RAFTS),
    # piles
    F("pile_dia", "piles", "Pile diameter", "m", methods=PILED),
    F("pile_length", "piles", "Pile length below cut-off (for quantities)", "m", methods=PILED),
    F("n_piles", "piles", "Number of piles under the ringwall", "-", kind="int", design_variable=True,
      bounds=(8, 400), step=4, methods=("piled_ringwall",)),
    F("pile_spacing", "piles", "Pile grid spacing (square grid)", "m", design_variable=True, bounds=(0.9, 6.0), step=0.1,
      methods=("piled_raft",)),
    F("pile_edge", "piles", "Minimum distance from pile centre to raft edge", "m", methods=("piled_raft",)),
    F("pile_comp", "piles", "Safe compression capacity per pile", "kN", methods=PILED),
    F("pile_tension", "piles", "Safe tension (uplift) capacity per pile", "kN", kind="nonneg", methods=PILED),
    F("pile_lateral", "piles", "Safe lateral capacity per pile", "kN", methods=PILED),
    F("pile_increase", "piles", "Pile capacity increase for seismic / wind", "-", needs_source_if_not=1.0, methods=PILED),
    F("pile_settlement", "piles", "Pile head settlement at safe load (load test)", "mm", kind="nonneg", methods=PILED),
    # ringwall as a beam between piles
    F("beam_bot_n", "ringbeam", "Bottom bars (count)", "-", kind="int", design_variable=True, bounds=(2, 60), step=2,
      methods=("piled_ringwall",)),
    F("beam_bot_dia", "ringbeam", "Bottom bar diameter", "mm", design_variable=True, methods=("piled_ringwall",)),
    F("beam_top_n", "ringbeam", "Top bars (count)", "-", kind="int", design_variable=True, bounds=(2, 60), step=2,
      methods=("piled_ringwall",)),
    F("beam_top_dia", "ringbeam", "Top bar diameter", "mm", design_variable=True, methods=("piled_ringwall",)),
    F("stirrup_dia", "ringbeam", "Stirrup diameter", "mm", methods=("piled_ringwall",)),
    F("stirrup_legs", "ringbeam", "Stirrup legs", "-", kind="int", methods=("piled_ringwall",)),
    F("stirrup_spacing", "ringbeam", "Stirrup spacing", "mm", design_variable=True, methods=("piled_ringwall",)),
    # ringwall reinforcement
    F("rw_pressure", "ringwall", "Soil pressure under the ringwall footing", "-", kind="choice",
      choices=("uniform (ring action)", "eccentric (free strip)"),
      help="uniform: the closed ring takes the eccentric moment by ring bending (M = m R, checked as RW-RING) and the "
           "soil pressure is P/b; eccentric: each metre treated as a free strip, P/b (1 + 6e/b) or partial contact. "
           "Empty: uniform for a circular ringwall", methods=WALL),
    F("K_lateral", "ringwall", "Lateral pressure coefficient on ringwall (K0 or Ka)", "-", methods=WALL),
    F("rw_tension_basis", "ringwall", "Ringwall hoop design basis", "-", kind="choice",
      choices=("uncracked (IS 3370)", "cracked (steel only)"),
      help="uncracked: concrete direct tension limited per IS 3370; cracked: hoop steel carries all tension", methods=WALL),
    F("sigma_ct_allow", "ringwall", "Permissible direct tension in concrete (IS 3370)", "MPa", methods=WALL),
    F("hoop_bar_dia", "ringwall", "Hoop bar diameter", "mm", design_variable=True, methods=WALL),
    F("hoop_bar_count", "ringwall", "Number of hoop bars (total, both faces)", "-", kind="int",
      design_variable=True, bounds=(4, 400), step=2, methods=WALL),
    F("vert_bar_dia", "ringwall", "Vertical bar diameter (each face)", "mm", design_variable=True, methods=WALL),
    F("vert_spacing", "ringwall", "Vertical bar spacing (each face)", "mm", design_variable=True, methods=WALL),
    # anchors
    F("n_anchors", "anchors", "Number of anchor bolts (0 = unanchored)", "-", kind="int",
      design_variable=True, bounds=(0, 160), step=4,
      help="Company standard: 32 bolts. The app never changes the count unless it is unlocked in the search limits."),
    F("bolt_circle", "anchors", "Anchor bolt circle diameter", "m"),
    F("anchor_dia", "anchors", "Anchor bolt diameter", "mm", design_variable=True, bounds=(20, 64),
      help="Standard metric size (M24 to M64). With the bolt count fixed at the standard, the app may pick a larger "
           "size where tension or shear needs it; confirm the size with the tank vendor, or lock it in the search "
           "limits if the vendor has fixed it."),
    F("anchor_embedment", "anchors", "Anchor embedment hef below top of ringwall", "m", design_variable=True,
      bounds=(0.3, 3.0), step=0.1),
    F("anchor_abrg", "anchors", "Anchor head / plate net bearing area Abrg", "mm2", design_variable=True,
      bounds=(500, 200000), step=2500),
    F("concrete_condition", "anchors", "Concrete condition at anchors (ACI 318)", "-", kind="choice",
      choices=("cracked", "uncracked")),
    F("anchor_fy", "anchors", "Anchor bolt yield strength fy", "MPa"),
    F("anchor_fu", "anchors", "Anchor bolt tensile strength fu", "MPa"),
    F("anchor_allow", "anchors", "Allowable tension per anchor (steel, from bolt spec)", "kN"),
    # quantities
    F("pcc_t", "quantities", "PCC thickness", "m"),
    F("pcc_offset", "quantities", "PCC projection beyond footing (each side)", "m", kind="nonneg"),
    F("work_space", "quantities", "Excavation working space (each side)", "m", kind="nonneg"),
    F("dist_bar_dia", "quantities", "Footing circumferential (distribution) bar diameter", "mm", design_variable=True,
      help="Bottom of the footing, around the ring: also the hoop steel for ring bending (RW-RING)", methods=STRIP),
    F("dist_spacing", "quantities", "Footing circumferential (distribution) bar spacing", "mm", design_variable=True,
      methods=STRIP),
    F("lap_percent", "quantities", "Lap allowance on circumferential bars", "%", kind="nonneg"),
    # cost rates
    F("rate_rcc", "cost", "RCC incl. formwork", "per m3"),
    F("rate_pcc", "cost", "PCC", "per m3"),
    F("rate_excavation", "cost", "Excavation", "per m3"),
    F("rate_backfill", "cost", "Backfill", "per m3"),
    F("rate_steel", "cost", "Reinforcement", "per t"),
    F("rate_anchor", "cost", "Anchor bolt assembly", "each"),
    F("rate_pile", "cost", "Pile (installed)", "per m", methods=PILED),
    F("rate_improve", "cost", "Ground improvement (treated volume)", "per m3"),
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
    # used by the ringwall calculation in the CAL-003 format (design/cal003.py)
    F("fs_stability", "criteria", "Factor of safety against sliding and overturning (IS 1904 cl. 17)", "-",
      help="Empty: 1.5", methods=("ringwall_strip",)),
    F("wind_bearing_increase", "criteria", "Bearing capacity increase, wind", "-", needs_source_if_not=1.0,
      help="From the soil report. Empty: 1.0 (no increase)", methods=("ringwall_strip",)),
    F("pad_bearing_increase", "criteria", "Factor on the gross bearing capacity under the tank (A.9)", "-",
      needs_source_if_not=1.0, help="Empty: 1.0. The issued calculation uses 1.25 without stating the basis",
      methods=("ringwall_strip",)),
    F("sbc_depth", "geotech", "Depth below FGL at which the SBC is given", "m",
      help="Gross capacity = (SBC + gamma x this depth). Empty: the founding depth Df", methods=("ringwall_strip",)),
    F("Ah", "seismic", "Horizontal seismic coefficient Ah (IS 1893)", "-", kind="nonneg",
      help="(Z/2)(I/R)(Sa/g). Empty: 1.5 Av (IS 1893: Av = 2/3 Ah)", methods=("ringwall_strip",)),
    F("seismic_line_load", "vendor", "Seismic vertical line load on the ringwall (vendor)", "kN/m", kind="nonneg",
      help="Optional. The larger of this and M / (pi beta^2 a^2) is used", methods=("ringwall_strip",)),
    F("settle_load", "vendor", "Tank load for settlement (sustained: empty tank + liquid at the normal level)", "kN",
      kind="nonneg", help="Empty: the vendor operating weight"),
    F("fill_gamma", "geotech", "Unit weight of the treated layer (sand / WMM)", "kN/m3",
      help="Used for the initial stress in the consolidation settlement. e.g. 22", methods=("ringwall_strip",)),
    F("cc_layer", "geotech", "Compression index Cc of the layer under the footing", "-", kind="nonneg",
      help="From the soil report. Empty: no consolidation settlement computed in this format",
      methods=("ringwall_strip",)),
    F("e0_layer", "geotech", "Initial void ratio e0 of the layer under the footing", "-", kind="nonneg",
      methods=("ringwall_strip",)),
    F("sbc_weak", "geotech", "SBC of the weak soil below the treated layer (shear criterion)", "kPa", kind="nonneg",
      help="IS 6403, from the soil report", methods=("ringwall_strip",)),
    F("sbc_fill", "geotech", "SBC of the treated layer material (shear criterion)", "kPa", kind="nonneg",
      help="IS 6403, from the soil report", methods=("ringwall_strip",)),
    F("sbc_weak_settle", "geotech", "SBC of the weak soil (settlement criterion)", "kPa", kind="nonneg",
      methods=("ringwall_strip",)),
    F("sbc_fill_settle", "geotech", "SBC of the treated layer (settlement criterion)", "kPa", kind="nonneg",
      methods=("ringwall_strip",)),
    F("fill_phi", "geotech", "Friction angle of the treated layer (for the failure depth Hcr)", "deg",
      kind="nonneg", methods=("ringwall_strip",)),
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
           "Bearing, footing steel and shear, ringwall hoop / tension, anchors, stability, settlement."),
    Method("ringwall", "RCC ringwall without separate footing", True,
           "Ringwall bears directly on the soil: bearing under the wall, hoop / tension, anchors, settlement."),
    Method("raft", "RCC raft foundation", True,
           "Raft bearing and eccentricity, plate bending (Winkler or rigid), shear at the shell, settlement."),
    Method("piled_ringwall", "Piled ringwall", True,
           "Pile compression / tension / lateral loads, ringwall as a beam between piles, tank pad on soil."),
    Method("piled_raft", "Piled raft", True,
           "Pile loads on a square grid, punching over piles, flat-slab bending (piles carry the full load)."),
    Method("other", "Other (describe in notes)", True,
           "Tank-level checks only (anchorage, sliding); foundation checks are for the engineer to define."),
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
    ("raft_t", "max", 1.5),
    ("raft_proj", "max", 2.0),
    ("raft_bot_spacing", "min", 100.0),
    ("raft_bot_dia", "max", 32.0),
    ("raft_top_spacing", "min", 100.0),
    ("raft_top_dia", "max", 32.0),
    ("n_piles", "max", 200.0),
    ("pile_spacing", "min", 1.5),
    ("beam_bot_n", "max", 40.0),
    ("beam_top_n", "max", 40.0),
    ("stirrup_spacing", "min", 100.0),
]


def schema_dict() -> dict:
    return {
        "search_limits": [{"key": k, "label": FIELD_BY_KEY[k].label, "unit": FIELD_BY_KEY[k].unit,
                           "which": w, "default": d, "methods": list(FIELD_BY_KEY[k].methods)}
                          for k, w, d in SEARCH_LIMITS],
        "groups": [{"key": k, "label": l} for k, l in GROUPS],
        "fields": [{**asdict(f), "methods": list(f.methods)} for f in FIELDS],
        "advisor": _advisor_questions(),
        "quickstart": _quickstart_questions(),
        "site_options": _site_options(),
        "tables": {k: {"label": t["label"], "columns": [{"key": c[0], "label": c[1], "unit": c[2]}
                                                          for c in t["columns"]]}
                   for k, t in TABLES.items()},
        "methods": [asdict(m) for m in METHODS],
    }


def _advisor_questions() -> list[dict]:
    from .advisor import questions
    return questions()


def _site_options() -> dict:
    from .site import options
    return options()


def _quickstart_questions() -> dict:
    from .quickstart import questions
    return questions()
