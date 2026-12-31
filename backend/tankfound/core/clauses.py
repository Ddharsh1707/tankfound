"""Registry of code clauses the engine relies on.

Each check and calculation step cites one of these. The ``verified`` flag is kept for projects that record their
own clause check; it does not change any result.
"""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Clause:
    key: str
    standard: str
    edition: str
    reference: str
    title: str
    verified: bool = False
    verified_by: str = ""

    def to_dict(self) -> dict:
        return {
            "key": self.key, "standard": self.standard, "edition": self.edition,
            "reference": self.reference, "title": self.title,
            "verified": self.verified, "verified_by": self.verified_by,
        }


_REGISTRY: dict[str, Clause] = {}


def _reg(c: Clause) -> Clause:
    _REGISTRY[c.key] = c
    return c


API650_E_MASS = _reg(Clause("API650.E.6.1.1", "API 650", "13th ed. (2020)", "E.6.1.1",
                            "Effective impulsive and convective weights"))
API650_E_HEIGHT = _reg(Clause("API650.E.6.1.2.1", "API 650", "13th ed. (2020)", "E.6.1.2.1",
                              "Centre of action for ringwall overturning moment"))
API650_E_TI = _reg(Clause("API650.E.4.5.1", "API 650", "13th ed. (2020)", "E.4.5.1",
                          "Impulsive natural period"))
API650_E_TC = _reg(Clause("API650.E.4.5.2", "API 650", "13th ed. (2020)", "E.4.5.2",
                          "Convective (sloshing) period"))
API650_E_MRW = _reg(Clause("API650.E.6.1.5", "API 650", "13th ed. (2020)", "E.6.1.5",
                           "Ringwall overturning moment Mrw"))
API650_E_V = _reg(Clause("API650.E.6.1", "API 650", "13th ed. (2020)", "E.6.1",
                         "Design base shear (SRSS of impulsive and convective)"))
API650_E_J = _reg(Clause("API650.E.6.2.1.1.1", "API 650", "13th ed. (2020)", "E.6.2.1.1.1",
                         "Anchorage ratio J"))
API650_E_WA = _reg(Clause("API650.E.6.2.1.1", "API 650", "13th ed. (2020)", "E.6.2.1.1",
                          "Resisting force of annulus wa"))
RING_TWIST = _reg(Clause("THEORY.RING", "Ring theory", "Timoshenko, Strength of Materials Part II",
                        "Ring under uniformly distributed twisting couples",
                        "A closed ring loaded by a twisting couple m per unit length bends with M = m R about the "
                        "horizontal axis of its section; hoop stress = M y / I"))
API650_E_ANCH = _reg(Clause("API650.E.6.2.1.2", "API 650", "13th ed. (2020)", "E.6.2.1.2",
                           "Anchorage design load: PAB = (1.273 Mrw / D^2 - wt (1 - 0.4 Av)) pi D / nA"))
API650_ANCH_SPACING = _reg(Clause("API650.5.12.3", "API 650", "13th ed. (2020)", "5.12.3",
                                 "Anchor spacing around the tank not more than 3 m"))
API650_E_OVT = _reg(Clause("API650.E.6.2.3", "API 650", "13th ed. (2020)", "E.6.2.3",
                           "Foundation overturning stability (anchored tank)"))
API650_E_SLIDE = _reg(Clause("API650.E.7.6", "API 650", "13th ed. (2020)", "E.7.6",
                            "Sliding resistance"))
IS456_LOADS = _reg(Clause("IS456.T18", "IS 456", "2000", "Table 18",
                          "Partial safety factors for loads (1.5 DL+LL, 1.2 DL+LL+EL)"))
IS875_VB = _reg(Clause("IS875-3.6.2", "IS 875 Part 3", "2015", "6.2, Fig. 1 and Annex A", "Basic wind speed Vb"))
IS875_VZ = _reg(Clause("IS875-3.6.3", "IS 875 Part 3", "2015", "6.3", "Design wind speed Vz"))
IS875_PZ = _reg(Clause("IS875-3.7.2", "IS 875 Part 3", "2015", "7.2", "Design wind pressure pz, pd"))
IS875_F = _reg(Clause("IS875-3.7.4", "IS 875 Part 3", "2015", "7.4 / Table 25",
                      "Force coefficient method for circular sections"))
IS456_TENSION = _reg(Clause("IS456.38.1", "IS 456", "2000", "38.1 (0.87 fy)", "Design strength of steel in tension"))
IS456_EC = _reg(Clause("IS456.6.2.3.1", "IS 456", "2000", "6.2.3.1", "Short-term modulus Ec = 5000 sqrt(fck)"))
IS456_WALL_MIN = _reg(Clause("IS456.32.5", "IS 456", "2000", "32.5", "Minimum reinforcement in walls"))
IS3370_TENSION = _reg(Clause("IS3370-2.T1", "IS 3370 Part 2", "2009", "Table 1",
                             "Permissible direct tensile stress in concrete"))
ACI_17_GEN = _reg(Clause("ACI318.17.1", "ACI 318", "19", "17.1-17.5", "Anchoring to concrete: general, phi factors"))
ACI_17_NB = _reg(Clause("ACI318.17.6.2", "ACI 318", "19", "17.6.2", "Concrete breakout strength of anchor in tension"))
ACI_17_REINF = _reg(Clause("ACI318.17.5.2.1", "ACI 318", "19", "17.5.2.1(a) / R17.5.2.1",
                           "Anchor reinforcement in lieu of concrete breakout"))
ACI_17_PULL = _reg(Clause("ACI318.17.6.3", "ACI 318", "19", "17.6.3", "Pull-out strength in tension"))
ACI_17_STEEL = _reg(Clause("ACI318.17.7.1", "ACI 318", "19", "17.6.1 / 17.7.1", "Steel strength of anchor in tension and shear"))
ACI_17_VB = _reg(Clause("ACI318.17.7.2", "ACI 318", "19", "17.7.2", "Concrete breakout strength of anchor in shear"))
ACI_17_PRY = _reg(Clause("ACI318.17.7.3", "ACI 318", "19", "17.7.3", "Concrete pryout strength of anchor in shear"))
ACI_17_INT = _reg(Clause("ACI318.17.8", "ACI 318", "19", "17.8", "Interaction of tensile and shear forces"))
IS1893_LIQ = _reg(Clause("IS1893.1.6.3.4", "IS 1893 (Part 1)", "2016", "6.3.4 and Annex F",
                         "Liquefaction of saturated loose sands in seismic zones"))
IS8009_CONSOL = _reg(Clause("IS8009.1.consol", "IS 8009 (Part 1)", "1976", "Consolidation settlement",
                            "Consolidation settlement of clay from Cc, e0 and preconsolidation pressure"))
ACI_17_SB = _reg(Clause("ACI318.17.6.4", "ACI 318", "19", "17.6.4", "Side-face blowout strength"))
IS6403_BC = _reg(Clause("IS6403.5.1", "IS 6403", "1981 (reaff.)", "5.1",
                        "Ultimate net bearing capacity, general and local shear"))
IS6403_FACTORS = _reg(Clause("IS6403.T1", "IS 6403", "1981 (reaff.)", "Table 1",
                             "Bearing capacity factors Nc, Nq, Ngamma"))
IS8009_IMM = _reg(Clause("IS8009-1.IMM", "IS 8009 Part 1", "1976 (reaff.)", "Immediate settlement",
                         "Elastic settlement of flexible loaded area"))
IS8009_CONS = _reg(Clause("IS8009-1.CONS", "IS 8009 Part 1", "1976 (reaff.)", "Consolidation settlement",
                          "Primary consolidation, normally consolidated clay"))
BOUSSINESQ = _reg(Clause("THEORY.BOUSSINESQ", "Elastic theory", "n/a", "Boussinesq (1885)",
                         "Vertical stress under uniformly loaded circular area",
                         verified=True, verified_by="closed-form theory, validated in tests"))
IS456_FLEX = _reg(Clause("IS456.G-1.1", "IS 456", "2000", "Annex G-1.1(b)",
                         "Tension steel for singly reinforced rectangular section"))
IS456_MINST = _reg(Clause("IS456.26.5.2.1", "IS 456", "2000", "26.5.2.1",
                          "Minimum reinforcement in slabs, 0.12% for HYSD bars"))
IS456_SHEAR = _reg(Clause("IS456.40.2", "IS 456", "2000", "40.2 / Table 19",
                          "Design shear strength of concrete tau_c"))
IS456_SHEAR_SECTION = _reg(Clause("IS456.34.2.4.1", "IS 456", "2000", "34.2.4.1(a)",
                                  "One-way shear critical section at d from face (footings)"))
STATICS = _reg(Clause("THEORY.STATICS", "Statics", "n/a", "Equilibrium",
                      "Geometry, weights, P/A +/- M/Z", verified=True,
                      verified_by="first principles"))
PROJECT_SPEC = _reg(Clause("PROJECT.SPEC", "Project specification", "tender", "Tender limits",
                           "Project-specific acceptance limits"))

# --- raft and piled foundations (all to be verified against the licensed editions) ---
IS6403_SHAPE = _reg(Clause("IS6403.5.1.2", "IS 6403", "1981 (reaff.)", "5.1.2 (shape factors)",
                           "Shape factors for circular footings sc, sq, sgamma"))
IS2950_RIGID = _reg(Clause("IS2950-1.RIGID", "IS 2950 Part 1", "1981 (reaff.)", "Rigid foundation method",
                           "Raft treated as rigid: linear contact pressure P/A +/- M/Z"))
PLATE_AXI = _reg(Clause("THEORY.PLATE", "Plate theory", "Timoshenko & Woinowsky-Krieger, 2nd ed.",
                        "Ch. 3, axisymmetric bending of circular plates",
                        "Radial and tangential moments of a free circular plate (Kirchhoff)"))
IS456_PUNCH = _reg(Clause("IS456.31.6", "IS 456", "2000", "31.6.2 / 31.6.3.1",
                          "Punching shear: perimeter at d/2, tau_c' = ks 0.25 sqrt(fck)"))
IS456_FS_M0 = _reg(Clause("IS456.31.4.2.2", "IS 456", "2000", "31.4.2.2",
                          "Flat slab total design moment M0 = W Ln / 8, circular supports as equal-area squares"))
IS456_FS_DIST = _reg(Clause("IS456.31.4.3", "IS 456", "2000", "31.4.3.2 / 31.5.5",
                            "Interior span: -0.65 M0 / +0.35 M0; column strip 75% (negative), 60% (positive)"))
IS456_TAU_MAX = _reg(Clause("IS456.40.2.3", "IS 456", "2000", "40.2.3 / Table 20",
                            "Maximum shear stress tau_c,max"))
IS456_STIRRUPS = _reg(Clause("IS456.40.4", "IS 456", "2000", "40.4(a) / 26.5.1.6",
                             "Vertical stirrups Asv = Vus sv / (0.87 fy d); minimum Asv/(b sv) >= 0.4/(0.87 fy)"))
IS2911_PILE = _reg(Clause("IS2911.CAP", "IS 2911 Part 1 / Part 4", "2010 / 2013",
                          "Safe pile capacity (from geotech / load tests)",
                          "Pile working loads compared with engineer-supplied safe capacities"))


def is_verified(c: Clause) -> bool:
    """Verification state from the live registry (so marking a clause verified takes effect everywhere)."""
    reg = _REGISTRY.get(c.key)
    return (reg or c).verified


_ORIGINAL: dict[str, Clause] = {}


def reset_verification() -> None:
    """Restore the as-shipped verification state (used by tests)."""
    _REGISTRY.update(_ORIGINAL)


def get(key: str) -> Clause:
    return _REGISTRY[key]


def all_clauses() -> list[Clause]:
    return [ _REGISTRY[k] for k in _REGISTRY ]


def mark_verified(key: str, verified_by: str) -> Clause:
    """Return a verified copy of a clause; registry entry is replaced.

    Meant to be called from project configuration once an engineer has checked
    the clause against the licensed edition.
    """
    c = replace(_REGISTRY[key], verified=True, verified_by=verified_by)
    _REGISTRY[key] = c
    return c


_ORIGINAL.update(_REGISTRY)

# ------------------------------------------------------------------ as cited in the ringwall calculation (CAL-003)
IS1904_STAB = _reg(Clause("IS1904.17", "IS 1904", "1986", "17",
                          "Factor of safety against sliding and overturning (1.5, as cited in the calculation)"))
PIP_HOOP = _reg(Clause("PIP.STE03020.5.6.3.3", "PIP STE03020", "as cited", "5.6.3.3",
                       "Ringwall hoop steel As = 1.6 T / (0.9 fy), T the unfactored hoop tension"))
API650_B_RW = _reg(Clause("API650.B.4.2.3", "API 650", "13th ed. (2020)", "Annex B, B.4.2.3(d)",
                          "Ringwall minimum steel 0.0025 x cross-section area"))
IS456_FLEX_T = _reg(Clause("IS456.6.2.2", "IS 456", "2000", "6.2.2",
                           "Flexural tensile strength 0.7 sqrt(fck) (used in the calculation as the allowable tension)"))
API650_E_COUNTER = _reg(Clause("API650.E.6.2.3/F.7.5", "API 650", "13th ed. (2020)", "E.6.2.3 and F.7.5",
                               "Counterbalancing weight; product over the inside of the ringwall x (1 - 0.4 Av)"))
API650_SETTLE = _reg(Clause("API650.7.3.6", "API 650", "13th ed. (2020)", "7.3.6.5 / 7.3.6.6",
                            "Settlement measurement; 1 in 300 along the periphery (as cited)"))
IS1893_AH = _reg(Clause("IS1893.1.6.4.2", "IS 1893 (Part 1)", "2016", "6.4.2",
                        "Ah = (Z/2)(I/R)(Sa/g); Av = 2/3 Ah"))
SOIL_PROPORTIONAL = _reg(Clause("THEORY.LAYERED-BC", "Two-layer bearing capacity", "as cited",
                                "Proportional method, Hcr = B tan(45 + phi/2) (Terzaghi failure zone)",
                                "Bearing capacity of a treated layer over weak soil"))
STEINBRENNER = _reg(Clause("THEORY.STEINBRENNER", "Elastic theory", "Bowles, Foundation Analysis and Design",
                           "Steinbrenner influence factors I1, I2", "Immediate settlement of a layer of finite depth"))
GEOMETRY = _reg(Clause("GEOM", "Geometry", "n/a", "Areas and dimensions", "Areas, radii and volumes from the dimensions",
                       verified=True, verified_by="first principles"))
VENDOR = _reg(Clause("VENDOR.DATA", "Tank vendor data", "data sheet / GA", "Vendor loads",
                     "Tank weights and loads from the vendor"))
EFF_STRESS = _reg(Clause("THEORY.EFFECTIVE-STRESS", "Soil mechanics", "Terzaghi", "Effective stress",
                         "sigma' = sum gamma' z; gamma' = gamma - gamma_w below the water table",
                         verified=True, verified_by="first principles"))
LOAD_SPREAD = _reg(Clause("THEORY.2TO1", "Soil mechanics", "approximate", "2:1 load spread",
                          "Stress at depth z: q (B / (B + z))^2, as used in the issued calculation"))
