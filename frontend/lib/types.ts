export type Status = "PASS" | "FAIL" | "NOT_CHECKED";

export interface FieldDef {
  key: string;
  group: string;
  label: string;
  unit: string;
  kind: "positive" | "nonneg" | "any" | "fraction" | "int" | "choice";
  help: string;
  choices: string[];
  design_variable: boolean;
  needs_source_if_not: number | null;
  methods: string[];          // foundation methods that use this field (empty = all)
  bounds?: [number, number] | null;
}

/** True if a field (or search limit) applies to the selected foundation method. */
export const forMethod = (methods: string[] | undefined, method: string) => !methods || methods.length === 0 || methods.includes(method);

export interface TableCol { key: string; label: string; unit: string }

export interface Schema {
  search_limits: { key: string; label: string; unit: string; which: "min" | "max"; default: number; methods: string[] }[];
  groups: { key: string; label: string }[];
  fields: FieldDef[];
  tables: Record<string, { label: string; columns: TableCol[] }>;
  methods: { key: string; label: string; supported: boolean; note: string }[];
  advisor: AdvisorGroup[];
  quickstart: QuickStartSchema;
}

export interface QuickStartItem { key: string; q: string; kind: string; unit?: string; choices?: string[]; default?: string | number | null; group?: string; source?: string; note?: string }
export interface DocFound { key: string; label: string; value: number | string; unit: string; where: string; text: string; note: string; raw?: string; others: (number | string)[] }
export interface DocRead { ok: boolean; message?: string; name?: string; lines?: number; found: DocFound[] }
export type TownRow = [string, string, string, string | null, string | null, number | null, string | null, [string, number, number][]];
export interface QuickStartSchema { standard_choices?: Record<string, StandardChoice[]>; towns?: TownRow[]; cities: { name: string; state: string; zone?: string; vb?: number; aliases?: string[] }[]; zones: string[]; wind_speeds: number[]; items: QuickStartItem[]; examples?: Record<string, Record<string, string>> }
export interface QuickStartDefault { group: string; key: string; label: string; value: number | string; unit: string; basis: string;
  standard?: { kind: "user" | "indian" | "international" | "project" | "assumption"; code: string; note: string }; choice?: string }
export interface StandardChoice { label: string; values: Record<string, number> }
export interface QuickStartResult {
  ok: boolean; message?: string; input?: DesignInput; chosen_input?: DesignInput;
  defaults?: QuickStartDefault[]; notes?: string[]; advice?: AdvisorResult;
}

export interface AdvisorItem { key: string; question: string; needed_for: string | string[]; unit: string; kind: string; choices: string[] }
export interface AdvisorGroup { key: string; title: string; intro: string; items: AdvisorItem[] }
export interface AdvisorOption {
  method: string; label: string; status: "safe" | "tank" | "improve" | "ground" | "inputs" | "no"; headline: string; reasons: string[];
  missing?: string[]; cost?: number | null; objective?: string; dims?: Record<string, number>;
  counts?: Record<string, number>; conditions?: string[];
  improvement?: { sbc_net: number; settlement_factor?: number | null; settlement_centre: number; settlement_edge: number; settlement_diff: number };
  guide?: ImprovementGuide; input?: DesignInput; fixes?: AdvisorFix[];
  breakdown?: Record<string, number> | null; unpriced?: string[]; quantities?: Record<string, number> | null; what_happens?: string[];
  max_util?: number; governing?: string; reserve_pct?: number;
  /** a design given with fixed sizes (e.g. an issued calculation), checked exactly as given */
  given?: boolean;
}
export interface Price { total: number | null; breakdown: Record<string, number>; unpriced: string[]; missing: string[]; quantities: Record<string, number>; concrete?: number; steel?: number; excavation?: number }
export interface AdvisorFix {
  check_id: string; name: string; targets: string[];
  values: { variable: string; label: string; unit: string; from: number | string | null; to: number | string | null; utilisation_after: number | null }[];
}
export interface AdvisorResult {
  ready: boolean; missing?: string[]; message?: string; options: AdvisorOption[]; recommendation: string | null;
  top_above_fgl?: number | null; objective?: string; seconds?: number; note?: string;
 reserve_pct?: number | null;}

export interface FieldValue { value: number | string | null; verified: boolean; source: string }
export interface TableValue { rows: Record<string, string | number | null>[]; verified: boolean; source: string }

export interface Meta {
  project_name: string;
  project_number: string;
  tank_id: string;
  revision: string;
  method: string;
  method_notes: string;
  limits: Record<string, { allowed?: boolean; min?: number | string | null; max?: number | string | null }>;
  confirmations?: Record<string, boolean>;
  /** Drawing-sheet details typed by the user: printed on the drawings as given, never used by a check. */
  drawing?: DrawingDetails;
  reference?: string;
  explanations?: { cause: string; text: string; date: string; changes: { label: string; from: unknown; to: unknown; unit: string }[] }[];
}

export interface DrawingDetails {
  client?: string; consultant?: string; contractor?: string; doc_no?: string; drawn?: string; checked?: string;
  approved?: string; dept?: string; date?: string; rev_desc?: string; fgl_el?: number | string; hpp_el?: number | string;
  slope?: string; leak_pipes_deg?: number | string; ring_drain_w?: number | string; n_tanks?: number | string;
  coordinates?: { tank: string; N: number | string; E: number | string }[]; reference_drawings?: string[]; notes?: string[];
  project_name?: string; tank_id?: string; revision?: string; improve_beyond?: number | string; improve_depth?: number | string;
}

export interface DesignInput {
  meta: Meta;
  values: Record<string, FieldValue>;
  shell_courses: TableValue;
  soil_layers: TableValue;
}

export interface Step {
  name: string; symbol: string; formula: string; substitution: string;
  value: number; unit: string; note: string;
  clause: { standard: string; reference: string; edition: string; verified: boolean } | null;
}

export interface Check {
  check_id: string;
  name: string;
  status: Status;
  demand: number | null;
  capacity: number | null;
  comparator: string;
  difference: number | null;
  utilisation: number | null;
  unit: string;
  load_case: string;
  clause: Step["clause"];
  unverified_inputs: string[];
  missing_inputs: string[];
  corrective_actions: string[];
  steps: Step[];
  explanation: { headline: string; why: string; actions?: string[]; inputs?: string[]; purpose?: string; near_limit?: boolean };
}

export interface RunResult {
  meta: Meta;
  input_errors: Record<string, string>;
  checks: Check[];
  derived: (Omit<Step, "clause"> & { clause: Step["clause"] })[];
  warnings: string[];
  method_supported: boolean;
  screening?: { id: string; item: string; needed: boolean; reason: string }[];
  readiness?: { level: "ready" | "confirm" | "open" | "estimate" | "fail"; badge: string; note: string; open: number;
    items: { key: string; ok: boolean; item: string; detail: string; user?: boolean }[] };
  scope?: { item: string; ref: string; by: string; note: string }[];
  quantities?: { lines: { item: string; quantity: number; unit: string; basis: string }[]; missing: string[]; unverified_inputs?: string[] };
  summary: {
    counts: Record<Status, number>;
    engineering_feasible: boolean;
    numerically_passing: boolean;
    not_implemented?: number;
    note: string;
  };
}

export interface SuggestionOption {
  variable: string; label: string; unit: string; from: number | string; to: number | string;
  changes: Record<string, number>;
  check_after: { demand: number; capacity: number; utilisation: number };
  still_failing: string[];
  /** checks that pass now but would fail with this change */
  new_failures?: string[];
  fixes_this?: boolean; all_pass?: boolean;
  /** the fix in words, e.g. "Footing bottom bar diameter and spacing: T12 @ 150 mm -> T12 @ 100 mm" */
  text?: string;
}

export interface Suggestion {
  check_id: string; name: string; options: SuggestionOption[]; targets: string[];
  no_design_variable: boolean; message: string; blocked?: string[];
}

export interface AutoResult {
  changes: Record<string, { from: number | null; to: number | null }>;
  history: { check_id: string; variable: string; from: number; to: number }[];
  input: DesignInput;
  recommendations: string[];
  remaining_failures: { check_id: string; name: string }[];
}

export interface Ring { name: string; kind: string; r_in: number; r_out: number; y0: number; y1: number }

export interface Geometry {
  units: string;
  frame: string;
  missing: { part: string; inputs: string[] }[];
  rings: Ring[];
  dims: { label: string; a: number[]; b: number[]; group?: string }[];
  level_marks?: { name: string; y: number; label: string; group: string }[];
  notes?: { text: string; at: number[]; group: string }[];
  pad?: Ring;
  levels?: Record<string, number>;
  shell?: { r: number; courses: { n: number; y0: number; y1: number; t_mm: number }[] };
  liquid?: { r: number; y0: number; y1: number } | null;
  bottom_plate?: { r: number; t: number; y: number } | null;
  roof?: { type: string; y_base: number; rise: number; r: number } | null;
  anchors?: { n: number; radius?: number; dia?: number; positions: number[][]; y_bottom?: number; y_top?: number; note?: string; plate?: number | null; label?: string } | null;
  rebar?: {
    hoops?: { r: number; y: number; dia: number }[]; hoop_label?: string;
    vertical?: { faces: { r: number; count: number }[]; dia: number; y0: number; y1: number; label?: string };
    footing_radial?: { r0: number; r1: number; y: number; dia: number; count: number; label: string };
    raft_bottom?: { y: number; dia: number; bars: [number, number][]; y_second: number; label: string };
    raft_top?: { y: number; dia: number; bars: [number, number][]; y_second: number; label: string };
  } | null;
  ground?: {
    layers: { name: string; y0: number; y1: number; compressible: boolean; kind?: string; thickness?: number }[];
    gwt_y: number; extent_r: number; sbc_net?: number | null; basis?: string;
    improved?: { r: number; y0: number; y1: number; sbc_net: number } | null;
  } | null;
  piles?: { n: number; dia: number; positions: number[][]; y_top: number; y_bottom: number } | null;
}

export interface OptimiseResult {
  feasible: boolean; objective: string; explored: number; message?: string; candidates?: number;
  best_value?: number; baseline_value?: number | null;
  changes?: Record<string, { from: number | null; to: number | null }>;
  breakdown?: Record<string, number> | null; quantities?: Record<string, number>;
  input?: DesignInput; ranking?: Record<string, number>[];
  ground_failures: { check_id: string; name: string }[]; notes?: string[];
}

export interface RunListItem {
  id: string; created_at: string; tank_id: string; revision: string; note: string;
  input_snapshot_sha256: string; engine_version: string; summary: RunResult["summary"];
}

export interface ExtractItem {
  key: string; label: string; value: number; unit: string; expected_unit: string; page: number;
  quote: string; note: string; source: string; current?: number; conflict?: boolean;
}
export interface ExtractResult { document: string; items: ExtractItem[]; pages?: number; message?: string }

export interface ImprovementGuide {
  targets: string[];
  methods: { name: string; code: string; what: string; when: string; quantities?: { label: string; value: string }[] }[];
  compare?: { item: string; unit: string; now: number; limit_now?: number; needed: number; after: number; ok_now: boolean; short: number; note: string }[];
  soil?: { layer: string; item: string; unit: string; now: number; needed: number; change: string }[];
  zone?: { diameter: number; radius: number; area: number; top_level: number; bottom_level: number; thickness: number; volume: number;
    tank_diameter: number; outer_foundation_diameter: number; beyond_edge: number; depth_basis: string; note: string } | null;
  settlement_factor?: number;
  steps: { title: string; text: string }[];
}

/** The calculation in sheet format (design/calcsheet.py), with calculator checks and failure causes. */
export interface CalcLine { key: string; item: string; symbol: string; formula: string; sub: string; value: number | string | null; unit: string; ref: string; note: string }
export interface CalcSheet {
  tank_id: string; counts: { PASS: number; FAIL: number; NOT_CHECKED: number };
  comparison: { key: string; item: string; page: string; issued: number; ours: number; unit: string; same: boolean; why: string; formula: string; sub: string; ref: string }[];
  arith: { page: string; item: string; says: string; shown: string; value: number | null; result?: string; unit: string; note: string }[];
  why: { ids: string[]; title: string; kind: "real" | "input" | "default"; text: string; issued: string;
    action: Record<string, number | string> | null; action_label: string;
    checks: { id: string; name: string; demand: number | null; capacity: number | null; unit: string }[] }[];
}

/** An engineer's explanation read by the app (design/explanation.py). */
export interface ExplainResult {
  cause: string; accepted: boolean; reply: string; consequence: string; forms: string[]; notes: string[];
  changes: { key: string; label: string; from: number | string | null; to: number | string; unit: string }[];
  after?: { id: string; name: string; status: string; demand: number | null; capacity: number | null; unit: string }[];
  input: DesignInput | null;
}
