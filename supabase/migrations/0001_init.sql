-- tankfound: initial schema (Phase 2)
-- Every engineering input row carries unit, source and verification/approval
-- state. Calculation runs store a frozen JSON snapshot of their inputs so any
-- run can be reproduced exactly.

create extension if not exists "pgcrypto";

create type verification_status as enum ('unverified', 'verified', 'rejected', 'conflict');
create type approval_status     as enum ('pending', 'approved', 'rejected');
create type check_status        as enum ('PASS', 'FAIL', 'REVIEW', 'NOT_CHECKED');
create type foundation_type     as enum ('ringwall', 'raft', 'ringwall_strip', 'piled_raft', 'piled_ringwall', 'other');

create table users (
  id uuid primary key references auth.users(id) on delete cascade,
  full_name text not null,
  role text not null check (role in ('engineer', 'reviewer', 'approver', 'admin')),
  created_at timestamptz not null default now()
);

create table projects (
  id uuid primary key default gen_random_uuid(),
  project_name text not null,
  project_number text not null,
  tank_id text not null,
  client text,
  plant_location text,
  design_engineer uuid references users(id),
  design_reviewer uuid references users(id),
  design_revision text not null default '00',
  design_life_years numeric check (design_life_years > 0),
  standards jsonb not null default '[]'::jsonb,       -- [{standard, edition, amendments}]
  project_specifications jsonb not null default '[]'::jsonb,
  created_by uuid references users(id),
  created_at timestamptz not null default now(),
  unique (project_number, tank_id, design_revision)
);

create table design_revisions (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references projects(id) on delete cascade,
  revision text not null,
  parent_revision_id uuid references design_revisions(id),
  description text,
  created_by uuid references users(id),
  created_at timestamptz not null default now(),
  unique (project_id, revision)
);

create table uploaded_documents (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references projects(id) on delete cascade,
  file_name text not null,
  storage_path text not null,                         -- Supabase Storage object path
  doc_type text not null,                             -- MDS, GA, geotech, calc, drawing
  doc_number text,
  doc_revision text,
  sha256 text not null,
  uploaded_by uuid references users(id),
  uploaded_at timestamptz not null default now()
);

-- Generic traceable parameter: used by every input group via (table_name, field)
create table input_parameters (
  id uuid primary key default gen_random_uuid(),
  revision_id uuid not null references design_revisions(id) on delete cascade,
  group_name text not null,          -- tank_geometry, product_properties, vendor_loads, site_parameters, ...
  parameter text not null,
  value numeric,
  value_text text,
  unit text not null,
  source_document_id uuid references uploaded_documents(id),
  source_document text,
  source_revision text,
  source_page text,
  verification verification_status not null default 'unverified',
  approval approval_status not null default 'pending',
  approved_by uuid references users(id),
  approved_at timestamptz,
  note text,
  unique (revision_id, group_name, parameter)
);

create table tank_geometry (
  revision_id uuid primary key references design_revisions(id) on delete cascade,
  diameter_m numeric not null check (diameter_m > 0),
  shell_height_m numeric not null check (shell_height_m > 0),
  max_liquid_height_m numeric not null check (max_liquid_height_m > 0),
  min_liquid_height_m numeric check (min_liquid_height_m >= 0),
  bottom_elevation_m numeric,
  roof_type text,
  roof_slope numeric,
  roof_overhang_m numeric check (roof_overhang_m >= 0),
  bottom_plate_t_mm numeric check (bottom_plate_t_mm > 0),
  annular_plate_t_mm numeric check (annular_plate_t_mm > 0),
  annular_plate_width_mm numeric check (annular_plate_width_mm > 0),
  roof_plate_t_mm numeric check (roof_plate_t_mm > 0),
  steel_density_kg_m3 numeric check (steel_density_kg_m3 > 0),
  check (max_liquid_height_m <= shell_height_m)
);

create table shell_courses (
  id uuid primary key default gen_random_uuid(),
  revision_id uuid not null references design_revisions(id) on delete cascade,
  course_no int not null check (course_no >= 1),       -- 1 = bottom course
  height_m numeric not null check (height_m > 0),
  thickness_mm numeric not null check (thickness_mm > 0),
  material_grade text,
  corrosion_allowance_mm numeric not null default 0 check (corrosion_allowance_mm >= 0),
  unique (revision_id, course_no)
);

create table product_properties (
  revision_id uuid primary key references design_revisions(id) on delete cascade,
  stored_liquid text,
  density_kg_m3 numeric check (density_kg_m3 > 0),
  specific_gravity numeric check (specific_gravity > 0),
  operating_temp_c numeric,
  design_temp_c numeric,
  design_pressure_kpa numeric,
  design_vacuum_kpa numeric
);

create table vendor_loads (
  revision_id uuid primary key references design_revisions(id) on delete cascade,
  empty_weight_kn numeric, operating_weight_kn numeric, hydrotest_weight_kn numeric,
  wind_shear_kn numeric, wind_moment_knm numeric,
  seismic_shear_kn numeric, seismic_moment_knm numeric,
  anchorage_uplift_kn numeric
);

create table site_parameters (
  revision_id uuid primary key references design_revisions(id) on delete cascade,
  wind_standard text, basic_wind_speed_ms numeric, k1 numeric, k2 numeric, k3 numeric, k4 numeric,
  terrain_category int, importance_factor_wind numeric,
  seismic_standard text, seismic_zone text, zone_factor numeric, importance_factor_seismic numeric,
  response_reduction numeric, site_class text, damping_percent numeric,
  annex_e_params jsonb not null default '{}'::jsonb,
  gwt_elevation_m numeric, gwt_seasonal_max_m numeric, flood_level_m numeric, buoyancy_design_level_m numeric
);

create table geotechnical_layers (
  id uuid primary key default gen_random_uuid(),
  revision_id uuid not null references design_revisions(id) on delete cascade,
  layer_no int not null,
  classification text,
  depth_top_m numeric not null check (depth_top_m >= 0),
  thickness_m numeric not null check (thickness_m > 0),
  gamma_kn_m3 numeric check (gamma_kn_m3 > 0),
  gamma_sat_kn_m3 numeric check (gamma_sat_kn_m3 > 0),
  cohesion_kpa numeric check (cohesion_kpa >= 0),
  phi_deg numeric check (phi_deg >= 0 and phi_deg < 50),
  spt_n numeric, spt_n_corrected numeric,
  es_kpa numeric check (es_kpa > 0),
  poisson numeric check (poisson >= 0 and poisson < 0.5),
  cc numeric, cr numeric, e0 numeric, cv_m2_yr numeric, permeability_m_s numeric,
  preconsolidation_kpa numeric,
  unique (revision_id, layer_no)
);

create table geotechnical_capacity (
  revision_id uuid primary key references design_revisions(id) on delete cascade,
  net_allowable_sbc_kpa numeric,
  gross_allowable_sbc_kpa numeric,
  ultimate_bc_kpa numeric,
  improved_sbc_kpa numeric,
  sbc_basis text,                               -- required: which basis the report gives
  settlement_limit_centre_mm numeric,
  settlement_limit_edge_mm numeric,
  differential_ratio numeric
);

create table foundation_geometry (
  revision_id uuid primary key references design_revisions(id) on delete cascade,
  type foundation_type not null,
  ringwall_t_m numeric check (ringwall_t_m > 0),
  ringwall_h_m numeric check (ringwall_h_m > 0),
  footing_b_m numeric check (footing_b_m > 0),
  footing_d_m numeric check (footing_d_m > 0),
  inner_projection_m numeric check (inner_projection_m >= 0),
  outer_projection_m numeric check (outer_projection_m >= 0),
  founding_depth_m numeric check (founding_depth_m >= 0),
  levels jsonb not null default '{}'::jsonb,     -- TOC, HPP, FGL, BOF
  pcc_t_m numeric, fck_mpa numeric, fy_mpa numeric, cover_mm numeric,
  fill_gamma_kn_m3 numeric
);

create table reinforcement_details (
  id uuid primary key default gen_random_uuid(),
  revision_id uuid not null references design_revisions(id) on delete cascade,
  member text not null,              -- footing_bottom, ringwall_hoop, ringwall_vertical ...
  bar_dia_mm numeric not null check (bar_dia_mm > 0),
  spacing_mm numeric check (spacing_mm > 0),
  count int check (count > 0)
);

create table anchors (
  revision_id uuid primary key references design_revisions(id) on delete cascade,
  count int check (count >= 0),
  diameter_mm numeric check (diameter_mm > 0),
  material text, fy_mpa numeric, fu_mpa numeric,
  bolt_circle_m numeric check (bolt_circle_m > 0),
  embedment_mm numeric check (embedment_mm > 0)
);

create table load_combinations (
  id uuid primary key default gen_random_uuid(),
  revision_id uuid not null references design_revisions(id) on delete cascade,
  name text not null,
  condition text not null,           -- empty, operating, hydrotest
  factors jsonb not null,            -- {"DL":1.0,"LL":1.0,"EQ":1.0}
  capacity_increase numeric not null default 1.0,
  capacity_increase_source text,
  check (capacity_increase = 1.0 or capacity_increase_source is not null)
);

create table calculation_runs (
  id uuid primary key default gen_random_uuid(),
  revision_id uuid not null references design_revisions(id) on delete cascade,
  engine_version text not null,
  git_sha text not null,
  input_snapshot jsonb not null,          -- frozen inputs: reproducibility
  input_snapshot_sha256 text not null,
  clause_registry jsonb not null,         -- verification state of clauses at run time
  run_by uuid references users(id),
  run_at timestamptz not null default now()
);

create table calculation_results (
  id uuid primary key default gen_random_uuid(),
  run_id uuid not null references calculation_runs(id) on delete cascade,
  check_id text not null,
  name text not null,
  status check_status not null,
  demand numeric, capacity numeric, comparator text, unit text,
  load_case text, clause jsonb, steps jsonb not null,
  unverified_inputs jsonb, missing_inputs jsonb, corrective_actions jsonb
);

create table validation_tests (
  id uuid primary key default gen_random_uuid(),
  engine_version text not null,
  git_sha text not null,
  test_id text not null,
  outcome text not null check (outcome in ('passed', 'failed', 'skipped')),
  detail text,
  ran_at timestamptz not null default now()
);

create table optimisation_runs (
  id uuid primary key default gen_random_uuid(),
  base_run_id uuid not null references calculation_runs(id),
  objective text not null,
  variables jsonb not null,          -- approved design variables with bounds
  history jsonb not null default '[]'::jsonb,
  feasible boolean,
  best_run_id uuid references calculation_runs(id),
  created_at timestamptz not null default now()
);

create table extracted_parameters (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references uploaded_documents(id) on delete cascade,
  parameter text not null,
  value numeric, value_text text, unit text,
  page text, confidence numeric check (confidence between 0 and 1),
  verification verification_status not null default 'unverified',
  verified_by uuid references users(id),
  verified_at timestamptz
);

create table engineering_reports (
  id uuid primary key default gen_random_uuid(),
  run_id uuid not null references calculation_runs(id),
  storage_path text not null,
  sha256 text not null,
  generated_at timestamptz not null default now()
);

create table approval_records (
  id uuid primary key default gen_random_uuid(),
  revision_id uuid not null references design_revisions(id),
  run_id uuid references calculation_runs(id),
  role text not null check (role in ('design_engineer', 'reviewer', 'approver')),
  user_id uuid not null references users(id),
  decision approval_status not null,
  comment text,
  signed_at timestamptz not null default now()
);

-- Results are immutable once written
create or replace function forbid_update() returns trigger language plpgsql as $$
begin raise exception 'calculation records are immutable'; end $$;
create trigger calc_runs_immutable before update on calculation_runs for each row execute function forbid_update();
create trigger calc_results_immutable before update on calculation_results for each row execute function forbid_update();

-- Row level security: enable on all tables; policies added with auth roles in Phase 10
do $$ declare t text; begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table %I enable row level security', t);
  end loop;
end $$;
