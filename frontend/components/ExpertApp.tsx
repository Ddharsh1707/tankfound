"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import { api, download, HOSTED, SUGGESTED_SOURCE } from "@/lib/api";
import { onEngineProgress } from "@/lib/engine-browser";
import { DocImport, OptimisePanel, Revisions } from "@/components/Extras";
import { AdvisorPanel } from "@/components/Advisor";
import { QuickStart } from "@/components/QuickStart";
import { forMethod, type AutoResult, type DesignInput, type Geometry, type RunResult, type Schema, type Suggestion, type SuggestionOption } from "@/lib/types";
import type { PartStatus } from "@/components/TankModel";

const TankModel = dynamic(() => import("@/components/TankModel"), {
  ssr: false, loading: () => <p className="text-sm text-steel">Loading 3D viewer…</p>,
});
import { MethodStep } from "@/components/MethodStep";
import { InputsStep } from "@/components/InputsStep";
import { ResultsStep } from "@/components/ResultsStep";
import { Button } from "@/components/ui";

type Tab = "method" | "inputs" | "results" | "model" | "revisions";

function blank(schema: Schema): DesignInput {
  return {
    meta: { project_name: "", project_number: "", tank_id: "", revision: "", method: "ringwall_strip", method_notes: "", limits: {} },
    values: Object.fromEntries(schema.fields.map((f) => [f.key, { value: null, verified: false, source: "" }])),
    shell_courses: { rows: [{}], verified: false, source: "" },
    soil_layers: { rows: [{}], verified: false, source: "" },
  };
}

type Snapshot = { input?: DesignInput; tab?: Tab };

export default function ExpertApp({ initial }: { initial?: Snapshot } = {}) {
  const [schema, setSchema] = useState<Schema | null>(null);
  const [presets, setPresets] = useState<(DesignInput & { key: string })[]>([]);
  const [input, setInputState] = useState<DesignInput | null>(null);
  const [result, setResult] = useState<RunResult | null>(null);
  const [suggestions, setSuggestions] = useState<Record<string, Suggestion>>({});
  const [auto, setAuto] = useState<AutoResult | null>(null);
  const [tab, setTab] = useState<Tab>(initial?.tab ?? "method");
  const [engineMsg, setEngineMsg] = useState<string>("");
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState("");
  useEffect(() => (HOSTED ? onEngineProgress(setEngineMsg) : undefined), []);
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
      ringwall: failed(["RW-", "RB-"]) ? "FAIL" : "OK",
      footing: failed(["FTG-", "BRG-RW", "BRG-SBC", "UPL-", "RAFT-"]) ? "FAIL" : "OK",
      piles: failed(["PILE-"]) ? "FAIL" : "OK",
      anchors: failed(["ANCH-"]) ? "FAIL" : "OK",
      ground: failed(["BRG-PAD", "SET-"]) ? "FAIL" : "OK",
    };
  }, [result, stale]);

  useEffect(() => {
    Promise.all([api.schema(), api.presets()])
      .then(([s, p]) => { setSchema(s); setPresets(p); setInputState(initial?.input ?? blank(s)); })
      .catch((e) => setError(HOSTED ? `The calculation engine could not start in this browser: ${e.message}. Reload the page to retry.`
        : `Cannot reach the calculation engine. Start it with "uvicorn tankfound.api.main:app" (${e.message})`));
  }, []);

  useEffect(() => {
    const hot = (window as unknown as { claude?: { hot?: { snapshot?: (f: () => Snapshot) => void } } }).claude?.hot;
    hot?.snapshot?.(() => ({ input: input ?? undefined, tab }));
  }, [input, tab]);

  const [quick, setQuick] = useState(false);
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

  const load = (inp: DesignInput) => {
    const c = structuredClone(inp); c.meta.limits ??= {};
    setInputState(c); setResult(null); setSuggestions({}); setAuto(null); setStale(false); setTab("method");
  };
  const fileName = (ext: string) => `${(input?.meta.tank_id || "tank").replace(/[^A-Za-z0-9 ._-]/g, "")}_rev_${(input?.meta.revision || "").replace(/[^A-Za-z0-9 ._-]/g, "")}.${ext}`;
  const [runsKey, setRunsKey] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const act = async (f: () => Promise<void>) => { setBusy(true); setError(null); try { await f(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); } };
  const toolbar = input && (
    <div className="flex flex-wrap items-center gap-1.5">
      <Button kind="secondary" disabled={busy} onClick={() => act(async () => download(await api.reportPdf(input), fileName("pdf")))}>PDF report</Button>
      <Button kind="secondary" disabled={busy} onClick={() => act(async () => download(await api.reportXlsx(input), fileName("xlsx")))}>Excel</Button>
      {noteOpen ? (
        <span className="flex items-center gap-1.5">
          <input autoFocus value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note for this revision"
            className="w-56 rounded border border-line px-2 py-1.5 text-sm" />
          <Button disabled={busy} onClick={() => act(async () => {
            const r = await api.saveRun(input, note); setRunsKey((k) => k + 1); setNoteOpen(false); setNote("");
            setNotice(`Revision saved (fingerprint ${r.input_snapshot_sha256.slice(0, 12)}…)`);
          })}>Save</Button>
          <Button kind="ghost" onClick={() => setNoteOpen(false)}>Cancel</Button>
        </span>
      ) : <Button kind="secondary" disabled={busy} onClick={() => setNoteOpen(true)}>Save revision</Button>}
      <Button kind="ghost" onClick={() => act(() => download(new Blob([JSON.stringify(input, null, 1)], { type: "application/json" }), fileName("json")))}>Save file</Button>
      <label className="cursor-pointer px-2 text-sm font-medium text-accent hover:underline">Open file
        <input type="file" accept="application/json" className="hidden" onChange={async (e) => {
          const f = e.target.files?.[0]; if (!f) return;
          try { load(JSON.parse(await f.text()) as DesignInput); } catch { setError("Not a valid project file"); }
          e.target.value = "";
        }} />
      </label>
    </div>
  );

  const runAuto = async () => {
    if (!input) return;
    setBusy(true);
    try { setAuto(await api.auto(input)); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  const tabs: [Tab, string][] = [["method", "1 · Project & method"], ["inputs", "2 · Design inputs"], ["results", "3 · Checks & suggestions"], ["model", "4 · 3D model"], ["revisions", "5 · Revisions"]];
  const missingCount = input && schema ? schema.fields.filter((f) => { if (!forMethod(f.methods, input.meta.method)) return false; const v = input.values[f.key]?.value; return v === null || v === undefined || v === ""; }).length : 0;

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
                if (p) { const { key: _k, ...rest } = p; void _k; load(rest); }
                else if (e.target.value === "__blank") { setInputState(blank(schema)); setResult(null); }
              }}>
              <option value="" disabled>Load…</option>
              <option value="__blank">Blank design</option>
              {presets.map((p) => <option key={p.key} value={p.key}>Example: {p.meta.tank_id} · Rev {p.meta.revision}</option>)}
            </select>
            <Button onClick={() => input && run(input)} disabled={busy || !input}>{busy ? "Checking…" : "Run all checks"}</Button>
          </div>
        )}
      </header>

      {toolbar && <div className="-mt-3 mb-4 flex justify-end">{toolbar}</div>}
      {notice && <div className="mb-4 rounded border border-pass bg-pass-bg px-4 py-2 text-sm text-pass" onClick={() => setNotice(null)}>{notice}</div>}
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

      {!schema || !input ? (error ? null : (
        <div className="rounded-md border border-line bg-white p-6">
          <p className="font-semibold">Starting the calculation engine</p>
          <p className="mt-1 text-sm text-steel">{HOSTED ? "The Python engine runs inside your browser. The first visit loads about 25 MB (cached afterwards); this takes 10–40 seconds." : "Connecting…"}</p>
          {HOSTED && <pre className="num mt-3 whitespace-pre-wrap text-xs text-accent">{engineMsg}</pre>}
        </div>)) :
        tab === "method" ? <>{(input.values.D?.value == null || quick) ? <div className="mb-5"><QuickStart schema={schema} labelOf={labelOf}
            onUse={(inp) => { setQuick(false); setInputState(inp); run(inp); }} /></div> :
            <div className="mb-3 flex justify-end"><Button kind="ghost" onClick={() => setQuick(true)}>Quick start a new tank from the city…</Button></div>}
          <div className="mb-5"><AdvisorPanel schema={schema} input={input} setInput={setInput} labelOf={labelOf}
            onUse={(inp) => { setInputState(inp); run(inp); }} /></div><MethodStep schema={schema} input={input} setInput={setInput} />
          <div className="mt-5 flex justify-end"><Button onClick={() => setTab("inputs")}>Next: design inputs →</Button></div></> :
        tab === "inputs" ? <>{!HOSTED && <div className="mb-5"><DocImport input={input} onAccept={(items) => setInput((d) => {
            const values = { ...d.values };
            items.forEach((i) => { values[i.key] = { value: i.value, verified: false, source: i.source }; });
            return { ...d, values };
          })} /></div>}<InputsStep schema={schema} input={input} setInput={setInput} serverErrors={result?.input_errors ?? {}} />
          <div className="mt-5 flex justify-end"><Button onClick={() => run(input)} disabled={busy}>Run all checks →</Button></div></> :
        tab === "revisions" ? <Revisions refreshKey={runsKey} onLoad={load} /> :
        tab === "model" ? (geom ? null : <p className="text-sm text-steel">Building model…</p>) :
        result ? <>{result.method_supported && <div className="mb-5"><OptimisePanel input={input} labelOf={labelOf}
          onApply={(inp) => { setInputState(inp); run(inp); }} /></div>}<ResultsStep result={result} suggestions={suggestions} auto={auto} busy={busy} labelOf={labelOf}
          onApply={(o: SuggestionOption) => apply(o.changes)} onAuto={runAuto}
          onApplyAuto={() => { if (auto) { setInputState(auto.input); run(auto.input); } }} /></> :
        <p className="text-sm text-steel">No results yet. Fill in the inputs and press <b>Run all checks</b>.</p>}
      {/* kept mounted once built (hidden on other tabs) so the camera state survives tab switches */}
      {geom && (
        <div className={tab === "model" ? "" : "hidden"}>
          <TankModel g={geom} status={partStatus}
            statusNote={!result ? "Run the checks to colour failing parts." : stale ? "Inputs changed since the last run: colours are off until you rerun." :
              "Red: ringwall (hoop / tension / steel, beam between piles), footing or raft (bearing, flexure, shear, punching, uplift), piles (compression, tension, lateral), anchors, or tank pad and soil (pad bearing, settlement)."} />
        </div>
      )}
    </div>
  );
}
