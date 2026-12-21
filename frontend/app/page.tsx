"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import { api, SUGGESTED_SOURCE } from "@/lib/api";
import type { AutoResult, DesignInput, Geometry, RunResult, Schema, Suggestion, SuggestionOption } from "@/lib/types";
import type { PartStatus } from "@/components/TankModel";

const TankModel = dynamic(() => import("@/components/TankModel"), {
  ssr: false, loading: () => <p className="text-sm text-steel">Loading 3D viewer…</p>,
});
import { MethodStep } from "@/components/MethodStep";
import { InputsStep } from "@/components/InputsStep";
import { ResultsStep } from "@/components/ResultsStep";
import { Button } from "@/components/ui";

type Tab = "method" | "inputs" | "results" | "model";

function blank(schema: Schema): DesignInput {
  return {
    meta: { project_name: "", project_number: "", tank_id: "", revision: "", method: "ringwall_strip", method_notes: "", limits: {} },
    values: Object.fromEntries(schema.fields.map((f) => [f.key, { value: null, verified: false, source: "" }])),
    shell_courses: { rows: [{}], verified: false, source: "" },
    soil_layers: { rows: [{}], verified: false, source: "" },
  };
}

export default function Home() {
  const [schema, setSchema] = useState<Schema | null>(null);
  const [presets, setPresets] = useState<(DesignInput & { key: string })[]>([]);
  const [input, setInputState] = useState<DesignInput | null>(null);
  const [result, setResult] = useState<RunResult | null>(null);
  const [suggestions, setSuggestions] = useState<Record<string, Suggestion>>({});
  const [auto, setAuto] = useState<AutoResult | null>(null);
  const [tab, setTab] = useState<Tab>("method");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [geom, setGeom] = useState<Geometry | null>(null);

  // the 3D model follows the inputs live (debounced), independent of running the checks
  useEffect(() => {
    if (!input || tab !== "model") return;
    const h = setTimeout(() => { api.geometry(input).then(setGeom).catch((e) => setError((e as Error).message)); }, 350);
    return () => clearTimeout(h);
  }, [input, tab]);

  const partStatus: PartStatus = useMemo(() => {
    if (!result || stale) return {};
    const failed = (p: string[]) => result.checks.some((c) => c.status === "FAIL" && p.some((x) => c.check_id.startsWith(x)));
    return {
      ringwall: failed(["RW-"]) ? "FAIL" : "OK",
      footing: failed(["FTG-", "BRG-RW", "BRG-SBC", "UPL-"]) ? "FAIL" : "OK",
      anchors: failed(["ANCH-"]) ? "FAIL" : "OK",
      ground: failed(["BRG-PAD", "SET-"]) ? "FAIL" : "OK",
    };
  }, [result, stale]);

  useEffect(() => {
    Promise.all([api.schema(), api.presets()])
      .then(([s, p]) => { setSchema(s); setPresets(p); setInputState(blank(s)); })
      .catch((e) => setError(`Cannot reach the calculation engine. Start it with "uvicorn tankfound.api.main:app" (${e.message})`));
  }, []);

  const setInput = useCallback((f: (d: DesignInput) => DesignInput) => {
    setInputState((d) => (d ? f(d) : d)); setStale(true);
  }, []);

  const labelOf = useMemo(() => {
    const m = new Map(schema?.fields.map((f) => [f.key, `${f.label}${f.unit && f.unit !== "-" ? ` [${f.unit}]` : ""}`]) ?? []);
    return (k: string) => {
      const base = k.split(" (")[0];
      return (m.get(base) ?? ({ shell_courses: "Shell course table", soil_layers: "Soil layer table" } as Record<string, string>)[base] ?? base) + k.slice(base.length);
    };
  }, [schema]);

  const run = useCallback(async (inp: DesignInput) => {
    setBusy(true); setError(null); setAuto(null);
    try {
      const r = await api.run(inp);
      setResult(r); setStale(false); setTab("results");
      setSuggestions(r.summary.counts.FAIL > 0
        ? Object.fromEntries((await api.suggest(inp)).map((s) => [s.check_id, s])) : {});
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }, []);

  const apply = (changes: Record<string, number>) => {
    if (!input) return;
    const next: DesignInput = { ...input, values: { ...input.values } };
    for (const [k, v] of Object.entries(changes)) next.values[k] = { value: v, verified: false, source: SUGGESTED_SOURCE };
    setInputState(next); run(next);
  };

  const runAuto = async () => {
    if (!input) return;
    setBusy(true);
    try { setAuto(await api.auto(input)); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  const tabs: [Tab, string][] = [["method", "1 · Project & method"], ["inputs", "2 · Design inputs"], ["results", "3 · Checks & suggestions"], ["model", "4 · 3D model"]];
  const missingCount = input && schema ? schema.fields.filter((f) => { const v = input.values[f.key]?.value; return v === null || v === undefined || v === ""; }).length : 0;

  return (
    <div className="mx-auto max-w-7xl px-4 pb-24 pt-6 md:px-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-ink pb-4">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-accent">tankfound</div>
          <h1 className="text-2xl font-semibold">Storage tank foundation design</h1>
          {input?.meta.tank_id && <p className="text-sm text-steel">{input.meta.project_name} · Tank {input.meta.tank_id} · Rev {input.meta.revision}</p>}
        </div>
        {schema && (
          <div className="flex flex-wrap items-center gap-2">
            <select className="rounded border border-line bg-white px-2 py-1.5 text-sm" defaultValue=""
              onChange={(e) => {
                const p = presets.find((x) => x.key === e.target.value);
                if (p) { const { key: _k, ...rest } = p; void _k; const c = structuredClone(rest); c.meta.limits ??= {}; setInputState(c); setResult(null); setSuggestions({}); setAuto(null); setStale(false); }
                else if (e.target.value === "__blank") { setInputState(blank(schema)); setResult(null); }
              }}>
              <option value="" disabled>Load…</option>
              <option value="__blank">Blank design</option>
              {presets.map((p) => <option key={p.key} value={p.key}>Example: {p.meta.tank_id}</option>)}
            </select>
            <Button onClick={() => input && run(input)} disabled={busy || !input}>{busy ? "Checking…" : "Run all checks"}</Button>
          </div>
        )}
      </header>

      {error && <div className="mb-4 rounded border border-fail bg-fail-bg px-4 py-3 text-sm text-fail">{error}</div>}

      <nav className="mb-5 flex flex-wrap gap-1 border-b border-line">
        {tabs.map(([k, label]) => (
          <button key={k} type="button" onClick={() => setTab(k)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${tab === k ? "border-accent text-accent" : "border-transparent text-steel hover:text-ink"}`}>
            {label}{k === "inputs" && missingCount > 0 ? <span className="ml-1.5 rounded bg-nc-bg px-1.5 text-xs text-nc">{missingCount} empty</span> : null}
          </button>
        ))}
      </nav>

      {stale && result && tab === "results" && (
        <div className="mb-4 rounded border border-review bg-review-bg px-4 py-2 text-sm text-review">
          Inputs changed since this run. <button className="font-semibold underline" onClick={() => input && run(input)}>Rerun all checks</button>
        </div>
      )}

      {!schema || !input ? <p className="text-sm text-steel">{error ? "" : "Loading…"}</p> :
        tab === "method" ? <><MethodStep schema={schema} input={input} setInput={setInput} />
          <div className="mt-5 flex justify-end"><Button onClick={() => setTab("inputs")}>Next: design inputs →</Button></div></> :
        tab === "inputs" ? <><InputsStep schema={schema} input={input} setInput={setInput} serverErrors={result?.input_errors ?? {}} />
          <div className="mt-5 flex justify-end"><Button onClick={() => run(input)} disabled={busy}>Run all checks →</Button></div></> :
        tab === "model" ? (geom ? null : <p className="text-sm text-steel">Building model…</p>) :
        result ? <ResultsStep result={result} suggestions={suggestions} auto={auto} busy={busy} labelOf={labelOf}
          onApply={(o: SuggestionOption) => apply(o.changes)} onAuto={runAuto}
          onApplyAuto={() => { if (auto) { setInputState(auto.input); run(auto.input); } }} /> :
        <p className="text-sm text-steel">No results yet. Fill in the inputs and press <b>Run all checks</b>.</p>}
      {/* kept mounted once built (hidden on other tabs) so the camera state survives tab switches */}
      {geom && (
        <div className={tab === "model" ? "" : "hidden"}>
          <TankModel g={geom} status={partStatus}
            statusNote={!result ? "Run the checks to colour failing parts." : stale ? "Inputs changed since the last run: colours are off until you rerun." :
              "Red: ringwall (hoop / tension / vertical steel), footing (bearing, flexure, shear, uplift), anchors, or tank pad and soil (pad bearing, settlement)."} />
        </div>
      )}
    </div>
  );
}
