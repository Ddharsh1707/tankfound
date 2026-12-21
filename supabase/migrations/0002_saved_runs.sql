-- Saved calculation runs written by the engine (tankfound/store.py, SupabaseStore).
-- Each row is immutable and reproducible from its input snapshot.
create table if not exists saved_runs (
  id uuid primary key,
  created_at timestamptz not null default now(),
  engine_version text not null,
  git_sha text not null default '',
  tank_id text,
  revision text,
  note text,
  input_snapshot jsonb not null,
  input_snapshot_sha256 text not null,
  summary jsonb not null,
  checks jsonb not null
);
create index if not exists saved_runs_tank on saved_runs (tank_id, created_at desc);
create trigger saved_runs_immutable before update on saved_runs for each row execute function forbid_update();
alter table saved_runs enable row level security;
-- The engine writes with the service key (bypasses RLS). Add read policies per your auth roles.
