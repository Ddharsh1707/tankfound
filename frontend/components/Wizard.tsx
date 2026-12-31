"use client";
import AskAssistant from "./AskAssistant";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { api, download, HOSTED, savesThroughClaude } from "@/lib/api";
import { partsForCheck } from "@/lib/checkParts";
import { onEngineProgress } from "@/lib/engine-browser";
import type { QuickStartDefault, StandardChoice, ImprovementGuide, AdvisorOption, AdvisorResult, Check, DesignInput, DocFound, DrawingDetails, Geometry, Price, QuickStartItem, QuickStartResult, QuickStartSchema, RunResult, Schema, Suggestion, SuggestionOption, TownRow } from "@/lib/types";
import { fmt } from "./ui";
import Library from "./Library";
import { listAll, saveDesign, addDoc, newId, now, saveProject, statusFrom, type Design, type Project } from "@/lib/library";

const Cutaway3D = dynamic(() => import("./Cutaway3D"), {
  ssr: false, loading: () => <div className="grid h-[620px] place-items-center rounded-xl border border-line bg-white text-sm text-steel">Loading 3D model…</div>,
});

type City = QuickStartSchema["cities"][number];
type A = Record<string, string>;
const norm = (x: string) => x.toLowerCase().replace(/[^a-z]/g, "");
const findCity = (cs: City[], name: string) => { const n = norm(name); return n ? cs.find((c) => norm(c.name) === n || (c.aliases ?? []).some((x) => norm(x) === n)) : undefined; };

const STEPS = [
  { key: "site", title: "Site", sub: "Where is the tank?" },
  { key: "tank", title: "Tank", sub: "Size and contents" },
  { key: "soil", title: "Soil", sub: "What is under it?" },
  { key: "ground", title: "Ground", sub: "Can it be improved?" },
  { key: "cost", title: "Cost", sub: "What to keep lowest" },
  { key: "result", title: "Design", sub: "Your foundation" },
] as const;

const SOIL_CARDS: { key: string; title: string; hint: string; colour: string }[] = [
  { key: "Hard / stiff clay (dry, in deep bed)", title: "Hard / stiff clay", hint: "Hard to dent with a thumb", colour: "#c8763a" },
  { key: "Medium clay (indented by thumbnail)", title: "Medium clay", hint: "Thumbnail makes a dent", colour: "#c8763a" },
  { key: "Moist clay / sand-clay mix (thumb pressure)", title: "Moist clay / sandy clay", hint: "Thumb pressure dents it", colour: "#c8763a" },
  { key: "Soft clay (moderate thumb pressure)", title: "Soft clay", hint: "Thumb sinks in with some push", colour: "#9b5a8a" },
  { key: "Very soft clay (thumb penetrates)", title: "Very soft clay", hint: "Thumb goes in easily", colour: "#9b5a8a" },
  { key: "Compact gravel / sand and gravel", title: "Gravel / sand and gravel", hint: "Compact, stony", colour: "#9aa3ab" },
  { key: "Dense coarse sand (compact, dry)", title: "Dense sand", hint: "Compact coarse sand", colour: "#e6c35c" },
  { key: "Medium sand", title: "Medium sand", hint: "Medium dense sand", colour: "#e6c35c" },
  { key: "Fine / silty or loose sand", title: "Loose or silty sand", hint: "Loose, fine or silty", colour: "#e6c35c" },
];

const PRODUCTS = ["Water", "Diesel / HSD", "Petrol / gasoline", "Crude oil", "Acetic acid (glacial)", "Other (enter density)"];

/* --------------------------------------------------------------- small UI pieces */
function Field({ label, hint, children, required }: { label: string; hint?: string; children: React.ReactNode; required?: boolean }) {
  return (
    <label className="block">
      <span className="text-sm font-medium text-ink">{label}{required && <span className="text-fail"> *</span>}</span>
      {hint && <span className="ml-1.5 text-xs text-steel">{hint}</span>}
      <div className="mt-1.5">{children}</div>
    </label>
  );
}
function Num({ v, set, unit, placeholder }: { v?: string; set: (x: string) => void; unit?: string; placeholder?: string }) {
  return (
    <div className="flex items-center overflow-hidden rounded-lg border border-line bg-white focus-within:ring-2 focus-within:ring-accent/30">
      <input inputMode="decimal" value={v ?? ""} placeholder={placeholder} onChange={(e) => set(e.target.value.replace(",", "."))}
        className="num w-full px-3 py-2.5 text-base" />
      {unit && <span className="border-l border-line bg-paper px-3 py-2.5 text-sm text-steel">{unit}</span>}
    </div>
  );
}
function Choice({ options, v, set, cols = 2 }: { options: { key: string; title: string; hint?: string; colour?: string }[]; v?: string; set: (x: string) => void; cols?: number }) {
  return (
    <div className={`grid gap-2 ${cols === 3 ? "sm:grid-cols-3" : cols === 1 ? "" : "sm:grid-cols-2"}`}>
      {options.map((o) => (
        <button key={o.key} type="button" onClick={() => set(o.key)}
          className={`relative flex items-start gap-3 rounded-lg border px-3 py-2.5 pr-8 text-left transition ${v === o.key ? "border-accent bg-[#e7f0fb] ring-2 ring-accent/40" : "border-line bg-white hover:border-accent/50"}`}>
          {v === o.key && <span className="absolute right-2.5 top-2.5 grid h-4 w-4 place-items-center rounded-full bg-accent text-[10px] text-white">✓</span>}
          {o.colour && <span className="mt-0.5 h-5 w-5 shrink-0 rounded" style={{ background: o.colour }} />}
          <span>
            <span className="block text-sm font-medium">{o.title}</span>
            {o.hint && <span className="block text-xs text-steel">{o.hint}</span>}
          </span>
        </button>
      ))}
    </div>
  );
}
const yesNo = (yes: string, no: string) => [{ key: "Yes", title: "Yes", hint: yes }, { key: "No", title: "No", hint: no }];

type Town = { n: string; a: string; s: string; z: string | null; zb: string | null; v: number | null; vb: string | null; h: [string, number, number][] };
const toTown = (r: TownRow): Town => ({ n: r[0], a: r[1], s: r[2], z: r[3], zb: r[4], v: r[5], vb: r[6], h: r[7] });
const townLabel = (t: Town) => `${t.a}, ${t.s}`;

function CitySearch({ towns, value, onChange }: { towns: Town[]; value: string; onChange: (v: string) => void }) {
  const [open, setOpen] = useState(false);
  const n = norm(value.split(",")[0]);
  const hits = useMemo(() => {
    if (!n) return towns.slice(0, 60);
    const starts: Town[] = [], inside: Town[] = [];
    for (const t of towns) {
      const k = norm(t.a);
      if (k.startsWith(n)) starts.push(t); else if (k.includes(n) || norm(t.s).startsWith(n)) inside.push(t);
      if (starts.length > 80) break;
    }
    return [...starts, ...inside].slice(0, 80);
  }, [towns, n]);
  return (
    <div className="relative">
      <div className="flex items-center overflow-hidden rounded-lg border border-line bg-white focus-within:ring-2 focus-within:ring-accent/30">
        <svg viewBox="0 0 20 20" className="ml-3 h-4 w-4 text-steel" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="9" cy="9" r="6" /><path d="m14 14 4 4" /></svg>
        <input value={value} placeholder={`Search ${towns.length.toLocaleString()} Indian towns and cities…`} onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)} onChange={(e) => { onChange(e.target.value); setOpen(true); }}
          className="w-full px-3 py-2.5 text-base" />
      </div>
      {open && (
        <div className="absolute z-30 mt-1 max-h-80 w-full overflow-auto rounded-lg border border-line bg-white shadow-xl">
          {hits.map((t) => (
            <button key={`${t.n}|${t.s}`} type="button" onMouseDown={(e) => { e.preventDefault(); onChange(townLabel(t)); setOpen(false); }}
              className="flex w-full items-baseline justify-between gap-2 px-3 py-2 text-left hover:bg-paper">
              <span className="text-sm">{t.a} <span className="text-xs text-steel">{t.s}</span></span>
              <span className="num shrink-0 text-[11px] text-steel">
                {t.z ? `Zone ${t.z}` : "zone ?"}{t.zb === "list" ? " ✓" : ""} · {t.v ? `${t.vb === "list" ? "" : "≈"}${t.v} m/s` : "wind ?"}{t.vb === "list" ? " ✓" : ""}
              </span>
            </button>
          ))}
          {hits.length === 0 && <div className="px-3 py-2 text-sm text-steel">Not found. Type the nearest town instead, or keep this name and pick the zone and wind speed from the code maps.</div>}
          <div className="sticky bottom-0 border-t border-line bg-white px-3 py-1 text-[10px] text-nc">✓ = value printed in the code list (IS 1893 / IS 875 Annex A). ≈ = wind speed estimated, confirm on IS 875 Fig. 1.</div>
        </div>
      )}
    </div>
  );
}


/* --------------------------------------------------------------- upload */
const PRODUCT_RHO: Record<string, number> = { Water: 1000, "Diesel / HSD": 850, "Petrol / gasoline": 740, "Crude oil": 870, "Acetic acid (glacial)": 1049 };

/** Turn accepted document values into wizard answers. */
function applyFound(f: DocFound[], a: A): A {
  const x: A = { ...a };
  const v = (k: string) => f.find((q) => q.key === k)?.value;
  const num = (k: string) => { const y = v(k); return y === undefined ? undefined : String(Math.round(Number(y) * 1000) / 1000); };
  for (const k of ["D", "H", "HL", "pressure", "uplift", "uplift_vendor", "empty_t", "operating_t", "hydrotest_t", "Df", "pad",
    "pile_dia", "pile_length", "pile_comp", "pile_tension", "pile_lateral"]) { const y = num(k); if (y !== undefined) x[k] = y; }
  const rho = v("rho");
  if (rho !== undefined) {
    const match = Object.entries(PRODUCT_RHO).find(([, r]) => r === Number(rho));
    if (match) x.product = match[0]; else { x.product = "Other (enter density)"; x.rho = String(rho); }
  }
  if (v("sbc") !== undefined || v("es") !== undefined) { x.report = "Yes"; if (v("sbc") !== undefined) x.sbc = num("sbc")!; if (v("es") !== undefined) x.es = num("es")!; }
  const g = v("gwt");
  if (g !== undefined) { x.gwt_depth = String(g); x.gwt = Number(g) <= 5 ? "Shallow (at ground level)" : "Deep (more than 5 m down)"; }
  if (v("vb") !== undefined) { x.vb = String(v("vb")); x.vb_override = "1"; }
  if (v("zone") !== undefined) { x.zone = String(v("zone")); x.zone_override = "1"; }
  if (["pile_dia", "pile_comp"].every((k) => v(k) !== undefined)) x.piles = "Yes";
  return x;
}

function Upload({ onUse }: { onUse: (f: DocFound[]) => void }) {
  const [busy, setBusy] = useState(false);
  const [found, setFound] = useState<(DocFound & { file: string; use: boolean })[]>([]);
  const [msgs, setMsgs] = useState<string[]>([]);
  const [done, setDone] = useState(false);
  const read = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true); setDone(false);
    const all: (DocFound & { file: string; use: boolean })[] = [...found]; const m: string[] = [];
    for (const file of Array.from(files)) {
      try {
        const r = await api.readDocument(file);
        if (!r.ok) { m.push(r.message ?? `${file.name}: nothing read`); continue; }
        let n = 0;
        for (const f of r.found) {
          const i = all.findIndex((q) => q.key === f.key);
          const row = { ...f, file: file.name, use: true };
          if (i < 0) { all.push(row); n++; } else if (all[i].value !== f.value) { all[i].others = [...new Set([...all[i].others, f.value])]; }
        }
        m.push(`${file.name}: ${r.found.length} value${r.found.length === 1 ? "" : "s"} found${n < r.found.length ? ` (${r.found.length - n} already found in an earlier file)` : ""}${r.found.length === 0 ? " (no labelled values recognised)" : ""}`);
      } catch (e) { m.push(`${file.name}: ${(e as Error).message}`); }
    }
    setFound(all); setMsgs(m); setBusy(false);
  };
  return (
    <div className="rounded-xl border border-dashed border-accent/40 bg-[#f4f8fd] p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-sm font-semibold">Have documents? Upload them and we fill in what we find</div>
          <div className="text-xs text-steel">Soil report, tank vendor data sheet or design workbook: Excel, CSV or PDF with text (scanned PDFs cannot be read). Files stay in your browser.</div>
        </div>
        <label className="cursor-pointer rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white hover:bg-[#163d6c]">
          {busy ? "Reading…" : "Upload files"}
          <input type="file" multiple accept=".xlsx,.xlsm,.csv,.txt,.pdf" className="hidden" disabled={busy} onChange={(e) => { read(e.target.files); e.target.value = ""; }} />
        </label>
      </div>
      {msgs.length > 0 && <ul className="mt-2 text-xs text-steel">{msgs.map((x) => <li key={x}>• {x}</li>)}</ul>}
      {found.length > 0 && (
        <div className="mt-3">
          <table className="w-full text-xs">
            <thead><tr className="text-left text-steel"><th className="pb-1">Use</th><th className="pb-1">Value</th><th className="pb-1 text-right">Found</th><th className="pb-1 pl-3">Where (check it)</th></tr></thead>
            <tbody>
              {found.map((f, i) => (
                <tr key={f.key} className="border-t border-line align-top">
                  <td className="py-1.5"><input type="checkbox" checked={f.use} onChange={(e) => setFound((x) => x.map((q, j) => j === i ? { ...q, use: e.target.checked } : q))} className="accent-[#1d4e89]" /></td>
                  <td className="py-1.5 font-medium">{f.label}</td>
                  <td className="num whitespace-nowrap py-1.5 text-right">{typeof f.value === "number" ? fmt(f.value) : f.value} {f.unit}
                    {f.note && <div className="text-[10px] text-nc">{f.raw} · {f.note}</div>}
                    {f.others.length > 0 && <div className="text-[10px] text-review">also seen: {f.others.join(", ")}</div>}</td>
                  <td className="py-1.5 pl-3 text-steel"><span className="font-mono text-[10px]" title={f.file}>{f.file.length > 40 ? f.file.slice(0, 18) + "…" + f.file.slice(-18) : f.file} · {f.where}</span><div className="text-[11px]">“{f.text}”</div></td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-2 flex items-center gap-3">
            <button type="button" onClick={() => { onUse(found.filter((f) => f.use)); setDone(true); }}
              className="rounded-lg bg-accent px-4 py-1.5 text-xs font-semibold text-white">Use the ticked values</button>
            {done && <span className="text-xs text-pass">Filled in. Check each step; you can still change anything.</span>}
          </div>
        </div>
      )}
    </div>
  );
}

/* --------------------------------------------------------------- result helpers */
const STATUS_UI: Record<string, { t: string; cls: string; dot: string }> = {
  safe: { t: "Safe", cls: "bg-pass-bg text-pass", dot: "bg-pass" },
  tank: { t: "Foundation safe", cls: "bg-review-bg text-review", dot: "bg-review" },
  improve: { t: "Safe with ground improvement", cls: "bg-review-bg text-review", dot: "bg-review" },
  ground: { t: "Ground too weak", cls: "bg-fail-bg text-fail", dot: "bg-fail" },
  inputs: { t: "Needs pile data", cls: "bg-nc-bg text-nc", dot: "bg-nc" },
  no: { t: "Not suitable", cls: "bg-fail-bg text-fail", dot: "bg-fail" },
};
const KEY_DIMS: [string, string, string][] = [
  ["wall_t", "Ringwall thickness", "m"], ["wall_h", "Ringwall height", "m"], ["footing_b", "Footing width", "m"],
  ["footing_D", "Footing thickness", "m"], ["raft_t", "Raft thickness", "m"], ["raft_proj", "Raft projection", "m"],
  ["n_anchors", "Anchor bolts", "nos"], ["anchor_dia", "Anchor size", "mm"], ["pile_dia", "Pile diameter", "m"],
  ["pile_length", "Pile length", "m"], ["fck", "Concrete grade", "MPa"],
];
const val = (inp: DesignInput | undefined, k: string) => { const v = inp?.values[k]?.value; return typeof v === "number" ? v : v == null || v === "" ? null : Number(v); };

function Bar({ c }: { c: Check }) {
  if (c.demand == null || c.capacity == null || !c.capacity) return null;
  const ge = c.comparator === ">=";
  const u = ge ? c.capacity / Math.max(c.demand, 1e-9) : c.demand / c.capacity;
  const pct = Math.min(u, 1.25) / 1.25 * 100;
  return (
    <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-paper">
      <div className={`h-full rounded-full ${c.status === "PASS" ? (u > 0.9 ? "bg-review" : "bg-pass") : "bg-fail"}`} style={{ width: `${pct}%` }} />
    </div>
  );
}

const GROUPS: [string, string[]][] = [
  ["Soil bearing", ["BRG-"]], ["Settlement", ["SET-"]], ["Ringwall and footing", ["RW-", "FTG-"]],
  ["Raft", ["RAFT-"]], ["Piles and ring beam", ["PILE-", "RB-"]], ["Anchor bolts", ["ANCH-"]],
  ["Stability: sliding, overturning, uplift", ["SEIS-", "WIND-", "OVT-", "UPL-"]], ["Site", ["SITE-", "FOUNDATION"]],
];

function CheckCard({ c, onShow, getFix, onApplyFix }: {
  c: Check; onShow?: () => void;
  getFix?: (id: string) => Promise<Suggestion | undefined>;
  onApplyFix?: (o: SuggestionOption) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [fix, setFix] = useState<Suggestion | null | undefined>(undefined);
  const [applying, setApplying] = useState<string | null>(null);
  useEffect(() => {
    if (!open || c.status !== "FAIL" || !getFix || fix !== undefined) return;
    let off = false;
    getFix(c.check_id).then((f) => { if (!off) setFix(f ?? null); }).catch(() => { if (!off) setFix(null); });
    return () => { off = true; };
  }, [open, c.status, c.check_id, getFix, fix]);
  const e = c.explanation ?? { headline: "", why: "" };
  const tone = c.status === "FAIL" ? "border-fail/40 bg-fail-bg/40" : c.status === "NOT_CHECKED" ? "border-line bg-paper" : e.near_limit ? "border-review/40" : "border-line";
  return (
    <div className={`rounded-lg border ${tone} ${open ? "md:col-span-2" : ""}`}>
      <button type="button" onClick={() => setOpen(!open)} className="w-full px-3 py-2.5 text-left">
        <div className="flex items-start justify-between gap-2">
          <span className="text-sm font-medium">{c.name}</span>
          <span className="flex shrink-0 items-center gap-1.5">
            {e.near_limit && <span className="rounded-full bg-review-bg px-2 py-0.5 text-[10px] font-semibold text-review">NEAR LIMIT</span>}
            <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${c.status === "PASS" ? "bg-pass-bg text-pass" : c.status === "FAIL" ? "bg-fail-bg text-fail" : "bg-nc-bg text-nc"}`}>{c.status === "NOT_CHECKED" ? "TO CONFIRM" : c.status}</span>
            <span className="text-xs text-steel">{open ? "▲" : "▼"}</span>
          </span>
        </div>
        {c.demand != null && c.capacity != null
          ? <div className="num mt-0.5 text-xs text-steel">{fmt(c.demand)} {c.comparator === ">=" ? "≥ needed" : "vs allowed"} {fmt(c.capacity)} {c.unit !== "-" ? c.unit : ""}{c.utilisation != null ? ` · ${(c.utilisation * 100).toFixed(0)}% used` : ""}</div>
          : <div className="mt-0.5 text-xs text-steel">{c.missing_inputs[0]}</div>}
        <Bar c={c} />
      </button>
      {open && (
        <div className="space-y-3 border-t border-line px-4 py-3 text-sm">
          {onShow && <button type="button" onClick={onShow} className={`rounded-lg px-3 py-1 text-xs font-semibold ${c.status === "FAIL" ? "bg-fail text-white" : "border border-accent text-accent"}`}>Show this part in 3D</button>}
          {e.purpose && <p><span className="font-medium">What this checks: </span>{e.purpose}</p>}
          {e.headline && <p className={c.status === "FAIL" ? "text-fail" : "text-steel"}>{e.headline}</p>}
          {e.why && <p><span className="font-medium">Why it fails: </span>{e.why}</p>}
          {c.status === "FAIL" && getFix && (
            <div className="rounded-lg border border-pass/40 bg-pass-bg/40 p-3">
              <p className="font-medium">Values that make this pass</p>
              {fix === undefined && <p className="text-xs text-steel">Trying sizes and re-running the checks…</p>}
              {fix && fix.options.length > 0 && (
                <ul className="mt-2 space-y-2">
                  {fix.options.map((o, i) => (
                    <li key={i} className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-white px-3 py-2">
                      <div>
                        <div><b>{o.text ?? `${o.label}: ${o.from} → ${o.to} ${o.unit}`}</b>{i === 0 && !o.new_failures?.length ? <span className="ml-2 rounded-full bg-pass-bg px-2 py-0.5 text-[10px] font-semibold text-pass">BEST</span> : null}</div>
                        <div className="text-xs text-steel">
                          This check then at {Math.round((o.check_after?.utilisation ?? 0) * 100)}% of its limit
                          {o.new_failures?.length ? <span className="text-fail"> · but then fails: {o.new_failures.join(", ")}</span>
                            : <span className="text-pass"> · no other check fails because of it</span>}
                          {o.all_pass ? <span className="text-pass"> · every check passes</span> : ` · ${o.still_failing.length} other check${o.still_failing.length === 1 ? "" : "s"} still to fix`}
                        </div>
                      </div>
                      {onApplyFix && <button type="button" disabled={!!applying} onClick={async () => { setApplying(o.text ?? o.variable); try { await onApplyFix(o); } finally { setApplying(null); } }}
                        className="rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50">{applying === (o.text ?? o.variable) ? "Re-checking…" : "Apply and re-check"}</button>}
                    </li>
                  ))}
                </ul>
              )}
              {fix && fix.targets.length > 0 && <ul className="ml-5 mt-2 list-disc text-sm">{fix.targets.map((t) => <li key={t}>{t}</li>)}</ul>}
              {fix && !fix.options.length && !fix.targets.length && <p className="mt-1 text-sm">{fix.message || "No size within your limits makes this pass."}</p>}
              {fix === null && <p className="text-xs text-steel">Could not work out a value here.</p>}
              <p className="mt-2 text-[11px] text-steel">Each value was found by trying sizes in order (least steel or smallest change first), re-running this check, then re-running every check with it. Bar spacings follow IS 456 detailing limits.</p>
            </div>
          )}
          {(e.actions ?? c.corrective_actions ?? []).length > 0 && c.status === "FAIL" && !getFix && (
            <div><span className="font-medium">How to fix:</span><ul className="ml-5 list-disc">{(e.actions ?? c.corrective_actions).map((x) => <li key={x}>{x}</li>)}</ul></div>
          )}
          {c.steps.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead><tr className="text-left text-steel"><th className="pb-1 pr-2">Step</th><th className="pb-1 pr-2">Formula</th><th className="pb-1 pr-2">Numbers</th><th className="pb-1 pr-2 text-right">Result</th><th className="pb-1">Code</th></tr></thead>
                <tbody>
                  {c.steps.map((st, i) => (
                    <tr key={i} className="border-t border-line align-top">
                      <td className="py-1 pr-2">{st.name}{st.symbol ? <span className="text-steel"> ({st.symbol})</span> : null}{st.note ? <div className="text-[10px] text-nc">{st.note}</div> : null}</td>
                      <td className="py-1 pr-2 font-mono text-[11px]">{st.formula}</td>
                      <td className="py-1 pr-2 font-mono text-[11px] text-steel">{st.substitution}</td>
                      <td className="num whitespace-nowrap py-1 pr-2 text-right font-medium">{fmt(st.value)} {st.unit !== "-" ? st.unit : ""}</td>
                      <td className="whitespace-nowrap py-1 text-steel">{st.clause ? `${st.clause.standard} ${st.clause.reference}` : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {c.clause && <p className="text-xs text-steel">Governing clause: {c.clause.standard} {c.clause.reference} · load case: {c.load_case}</p>}
        </div>
      )}
    </div>
  );
}

const inr = (x: number | null | undefined) => (x == null ? "–" : "₹" + Math.round(x).toLocaleString("en-IN"));
const NICE: Record<string, string> = { "RCC total": "Reinforced concrete", "Reinforcement total": "Reinforcement steel", "PCC below footing": "PCC blinding",
  "Backfill to FGL": "Backfill", Excavation: "Excavation", Piles: "Piles", "Anchor bolts": "Anchor bolts", "Ground improvement": "Ground improvement" };
const RATE_OF: Record<string, string> = { "RCC total": "rate_rcc", "Reinforcement total": "rate_steel", "PCC below footing": "rate_pcc",
  "Backfill to FGL": "rate_backfill", Excavation: "rate_excavation", Piles: "rate_pile", "Anchor bolts": "rate_anchor", "Ground improvement": "rate_improve" };

function CostStep({ a, set, items }: { a: Record<string, string | undefined>; set: (k: string, v: string) => void; items: QuickStartItem[] }) {
  const rates = items.filter((i) => i.group === "rates");
  const obj = items.find((i) => i.key === "objective");
  useEffect(() => {
    if (!a.objective && obj?.default) set("objective", String(obj.default));
    for (const r of rates) if (a[r.key] === undefined && r.default != null) set(r.key, String(r.default));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items.length]);
  return (
    <div className="space-y-6">
      <Head t="What should the design keep lowest?" s="Every foundation type is sized in steps over every allowed size. Each size is checked against IS 456, IS 6403, IS 1893, IS 875 and API 650, and the cheapest size that passes every check is kept. The options are then ranked." />
      <Choice cols={2} v={a.objective} set={(x) => set("objective", x)} options={(obj?.choices ?? []).map((c) => ({ key: c, title: c,
        hint: c.startsWith("Lowest") ? "Recommended: concrete, steel, earthwork, anchors, piles and ground improvement priced with your rates" :
          c.includes("concrete") ? "Smallest concrete volume, no rates needed" : c.includes("steel") ? "Lightest reinforcement" : "Least digging" }))} />
      {(a.objective ?? "").startsWith("Lowest") && (
        <div>
          <h3 className="font-semibold">Rates</h3>
          <p className="mt-1 text-sm text-steel">Filled with suggested rates where a published source has them (CPWD Delhi Schedule of Rates 2023,
            basic rates, GST extra). Change any rate to your local or tender rate. A rate left empty is not priced, and the options that need it are marked.</p>
          <div className="mt-3 grid gap-x-6 gap-y-4 md:grid-cols-2">
            {rates.map((r) => (
              <div key={r.key}>
                <div className="text-sm font-medium">{r.q}</div>
                <div className="mt-1"><Num v={a[r.key]} set={(x) => set(r.key, x)} unit={r.unit} placeholder={r.default == null ? "enter your rate" : String(r.default)} /></div>
                <div className="mt-1 text-[11px] leading-snug text-steel">
                  {r.default != null
                    ? <>{String(a[r.key] ?? "") === String(r.default) ? "Suggested: " : <span className="text-review">Changed from the suggested {inr(Number(r.default))}. </span>}{r.source}. {r.note}</>
                    : <span className="text-review">No published rate to suggest. {r.note}</span>}
                  {r.default != null && String(a[r.key] ?? "") !== String(r.default) && <button type="button" className="ml-1 text-accent hover:underline" onClick={() => set(r.key, String(r.default))}>Use suggested</button>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="rounded-lg bg-paper px-4 py-3 text-sm text-steel">Press <b>Design my foundation</b>. Sizing every foundation type takes one to three minutes.
        On the result page, <b>Lowest cost options</b> explains what each option means. You can change the rates and the allowed sizes there and search again.</div>
    </div>
  );
}

function SafestAffordable({ adv, pick, onPick, onReserve }: {
  adv: AdvisorResult; pick: AdvisorOption | null; onPick: (o: AdvisorOption) => void; onReserve: (pct: number) => Promise<void>;
}) {
  const [pct, setPct] = useState<number>(adv.reserve_pct ?? 15);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const built = adv.options.filter((o) => ["safe", "tank", "improve"].includes(o.status) && o.input);
  const priced = built.filter((o) => o.objective === "cost" && o.cost != null);
  const cheapest = [...priced].sort((x, y) => (x.cost ?? 0) - (y.cost ?? 0))[0];
  const safest = [...built].sort((x, y) => (y.reserve_pct ?? -1) - (x.reserve_pct ?? -1))[0];
  const target = adv.reserve_pct ?? 0;
  const rec = target > 0 ? [...priced].filter((o) => !o.unpriced?.length).sort((x, y) => (x.cost ?? 0) - (y.cost ?? 0))[0] ?? cheapest : null;
  const go = async () => { setBusy(true); setErr(null); try { await onReserve(pct); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } };
  const card = (title: string, o: AdvisorOption | undefined, tone: string, note: string) => o && (
    <div className={`rounded-xl border p-3 ${tone}`}>
      <div className="text-[11px] font-semibold uppercase tracking-wider text-steel">{title}</div>
      <div className="mt-1 font-semibold">{o.label}</div>
      <div className="num mt-1 text-sm">{o.cost != null && o.objective === "cost" ? inr(o.cost) : "–"}{o.unpriced?.length ? " + unpriced" : ""} · reserve {o.reserve_pct != null ? `${o.reserve_pct.toFixed(1)}%` : "–"}</div>
      {o.improvement && <div className="mt-1 text-xs text-steel">Ground to {Number(o.improvement.sbc_net).toFixed(0)} kPa{(o.improvement.settlement_factor ?? 1) > 1 ? `, ${o.improvement.settlement_factor}× stiffer` : ""}</div>}
      <div className="mt-1 text-xs text-steel">{note}</div>
      {o.method !== pick?.method ? <button type="button" onClick={() => onPick(o)} className="mt-2 rounded-lg border border-accent px-3 py-1 text-xs font-semibold text-accent">Use this</button>
        : <div className="mt-2 text-xs font-semibold text-accent">Current design</div>}
    </div>
  );
  return (
    <div className="rounded-xl border-2 border-[#1f7a4d]/30 bg-[#f6fbf8] p-4">
      <h4 className="font-semibold">Safest and affordable</h4>
      <p className="mt-1 text-sm text-steel">A design that just meets the codes uses up to 100% of some limit. Ask for a <b>safety reserve</b>, and every foundation type is sized again
        so that no strength, bearing or settlement check uses more than the rest of its limit. The ground-improvement targets rise to match. Uplift, overturning and sliding keep
        their code factors of safety, which already contain a margin. The cheapest design that meets the reserve is the safest affordable choice.</p>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <span>Safety reserve:</span>
        {[0, 10, 15, 20, 25].map((p) => (
          <button key={p} type="button" onClick={() => setPct(p)} className={`rounded-full px-3 py-1 text-xs font-semibold ring-1 ${pct === p ? "bg-[#1f7a4d] text-white ring-[#1f7a4d]" : "bg-white ring-line"}`}>
            {p === 0 ? "None (code limit)" : `${p}%`}</button>
        ))}
        <button type="button" onClick={go} disabled={busy} className="ml-2 rounded-lg bg-[#1f7a4d] px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50">
          {busy ? "Sizing every foundation type… (1 to 3 minutes)" : "Compare all foundation types"}</button>
      </div>
      <p className="mt-2 text-xs text-steel">Now shown: {target > 0 ? `designs with a ${target}% reserve (every listed check at most ${100 - target}% of its limit)` : "designs to the code limit (no extra reserve)"}.</p>
      {err && <p className="mt-2 text-sm text-fail">{err}</p>}
      <div className="mt-3 grid gap-3 md:grid-cols-3">
        {(() => {
          // one card per foundation type: an option that is several of these at once gets one card with all its titles
          const items: { titles: string[]; o: AdvisorOption; tone: string; notes: string[] }[] = [];
          const add = (t: string, o: AdvisorOption | undefined | null, tone: string, note: string) => {
            if (!o) return;
            const ex = items.find((x) => x.o.method === o.method);
            if (ex) { ex.titles.push(t); if (note) ex.notes.push(note); } else items.push({ titles: [t], o, tone, notes: note ? [note] : [] });
          };
          add(`Recommended: safest affordable (${target}% reserve)`, rec, "border-[#1f7a4d] bg-white", "Cheapest design that keeps the reserve on every check.");
          add("Lowest cost", cheapest, "border-line bg-white", target > 0 ? "" : "Cheapest design that meets the codes; some checks are close to their limits.");
          add("Most reserve", safest, "border-line bg-white", safest?.governing ? `Closest to its limit: ${safest.governing}.` : "");
          return items.map((x) => <div key={x.o.method}>{card(x.titles.join(" · "), x.o, x.tone, x.notes.join(" "))}</div>);
        })()}
      </div>
      {built.length === 1 && <p className="mt-2 text-xs text-steel">Only one foundation type can be built with this reserve, so it is both the cheapest and the safest here.</p>}
      {built.length === 0 && <p className="mt-3 text-sm text-fail">No foundation type reaches this reserve within the size limits. Choose a smaller reserve, or widen the size limits below.</p>}
      {priced.some((o) => o.unpriced?.length) && <p className="mt-2 text-xs text-review">Some costs leave out items with no rate (for example ground improvement). A higher reserve can raise the ground-improvement target while saving concrete, so enter the improvement rate to compare fairly.</p>}
    </div>
  );
}

function CostTab({ adv, pick, inp, schema, onPick, onRecheck, onReserve }: {
  adv: AdvisorResult; pick: AdvisorOption | null; inp: DesignInput; schema: Schema;
  onPick: (o: AdvisorOption) => void; onRecheck: (i: DesignInput, g?: boolean) => Promise<void>; onReserve: (pct: number) => Promise<void>;
}) {
  const rateItems = (schema.quickstart.items ?? []).filter((i) => i.group === "rates");
  const curRate = (k: string) => { const v = inp.values[k]?.value; return v == null || v === "" ? "" : String(v); };
  const [rates, setRates] = useState<Record<string, string>>(() => Object.fromEntries(rateItems.map((r) => [r.key, curRate(r.key)])));
  const [priced, setPriced] = useState<Record<string, Price> | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const objective = adv.options.find((o) => o.objective)?.objective ?? "cost";
  const m = inp.meta.method;
  const vars = schema.fields.filter((f) => f.design_variable && (!f.methods?.length || f.methods.includes(m)) && inp.values[f.key] !== undefined && f.bounds);
  const [lim, setLim] = useState<Record<string, { allowed: boolean; min: string; max: string }>>(() => Object.fromEntries(vars.map((f) => {
    const l = inp.meta.limits?.[f.key] ?? {};
    return [f.key, { allowed: l.allowed !== false, min: l.min != null ? String(l.min) : "", max: l.max != null ? String(l.max) : "" }];
  })));

  const withRates = (i: DesignInput): DesignInput => {
    const values = { ...i.values };
    for (const r of rateItems) {
      const v = rates[r.key];
      if (v === "" || v == null) delete values[r.key];
      else if (String(i.values[r.key]?.value ?? "") !== v) values[r.key] = { value: Number(v), verified: false, source: "Rate entered by the user (Lowest cost)" };
    }
    return { ...i, values };
  };
  const reprice = async () => {
    setBusy("price"); setMsg(null);
    try {
      const out: Record<string, Price> = {};
      for (const o of adv.options) if (o.input) out[o.method] = await api.price(withRates(o.input as DesignInput));
      setPriced(out);
      await onRecheck(withRates(inp), false);
      setMsg("Costs recalculated with your rates for the sizes already found. To let the sizes change with the new rates, search again below.");
    } finally { setBusy(null); }
  };
  const research = async () => {
    setBusy("opt"); setMsg(null);
    try {
      const limits: DesignInput["meta"]["limits"] = { ...(inp.meta.limits ?? {}) };
      for (const f of vars) {
        const l = lim[f.key];
        limits[f.key] = { allowed: l.allowed, min: l.min === "" ? null : Number(l.min), max: l.max === "" ? null : Number(l.max) };
      }
      const start = withRates({ ...inp, meta: { ...inp.meta, limits } });
      const r = await api.optimise(start, objective);
      if (!r.feasible) { setMsg(`No size within these limits passes every check: ${r.message ?? ""}`); return; }
      await onRecheck(r.input as DesignInput, true);
      setMsg(`Done: lowest ${objective === "cost" ? "cost" : objective} ${objective === "cost" ? inr(r.best_value) : fmt(r.best_value)} after ${r.explored} size combinations. The design, 3D model, checks and report now use these sizes.`);
    } finally { setBusy(null); }
  };

  const rows = adv.options.map((o) => {
    const p = priced?.[o.method];
    return { o, total: p ? p.total : (o.objective === "cost" ? o.cost : null), breakdown: p ? p.breakdown : o.breakdown ?? {}, unpriced: p ? p.unpriced : o.unpriced ?? [] };
  });
  const buildable = (s: string) => ["safe", "tank", "improve"].includes(s);
  rows.sort((x, y) => (buildable(x.o.status) ? 0 : 1) - (buildable(y.o.status) ? 0 : 1) || (x.unpriced.length ? 1 : 0) - (y.unpriced.length ? 1 : 0)
    || (x.total ?? 1e30) - (y.total ?? 1e30));
  const best = rows.find((r) => buildable(r.o.status) && r.total != null && !r.unpriced.length)?.total ?? null;

  return (
    <div className="space-y-6">
      <SafestAffordable adv={adv} pick={pick} onPick={onPick} onReserve={onReserve} />
      <div className="rounded-xl bg-paper px-5 py-4 text-sm">
        <div className="font-semibold">How the lowest cost is found</div>
        <p className="mt-1 text-steel">For each foundation type, every allowed combination of sizes is tried in steps (for example wall thickness 0.3 m, 0.4 m, …; footing width in 0.05 m steps).
          Each combination is checked against the codes, the bars and anchors are sized, and the cheapest one that passes every check is kept. Soil, tank, material and code values are never changed.
          Objective now: <b>{objective === "cost" ? "lowest total cost" : `least ${objective}`}</b>.</p>
        {adv.recommendation && <p className="mt-2 font-medium">{priced ? "First search (rates before your change): " : ""}{adv.recommendation}</p>}
      </div>

      <div className="space-y-3">
        {rows.map(({ o, total, breakdown, unpriced }, i) => (
          <details key={o.method} open={i === 0} className={`rounded-xl border ${o.method === pick?.method ? "border-accent" : "border-line"}`}>
            <summary className="flex cursor-pointer flex-wrap items-center gap-3 px-4 py-3">
              <span className="w-6 text-center text-sm font-bold text-steel">{buildable(o.status) && total != null ? i + 1 : "–"}</span>
              <span className={`h-2.5 w-2.5 rounded-full ${STATUS_UI[o.status].dot}`} />
              <span className="flex-1 text-sm font-medium">{o.label} <span className={`ml-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${STATUS_UI[o.status].cls}`}>{STATUS_UI[o.status].t}</span>
                {o.method === pick?.method && <span className="ml-2 text-xs text-accent">current design</span>}</span>
              <span className="num text-sm font-semibold">{o.objective === "cost" || priced ? inr(total) : o.cost != null ? `${fmt(o.cost)} ${objective === "steel" ? "t" : "m³"}` : "–"}{unpriced.length > 0 && <span className="text-review"> +</span>}</span>
              {best != null && total != null && buildable(o.status) && !unpriced.length && total > best + 1 && <span className="text-xs text-steel">+{Math.round((total / best - 1) * 100)}%</span>}
              {o.reserve_pct != null && <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${o.reserve_pct >= 15 ? "bg-pass-bg text-pass" : o.reserve_pct >= 5 ? "bg-review-bg text-review" : "bg-paper text-steel"}`} title={o.governing ? `Closest to its limit: ${o.governing}` : ""}>reserve {o.reserve_pct.toFixed(1)}%</span>}
            </summary>
            <div className="border-t border-line px-4 py-3 text-sm">
              <div className="text-xs font-semibold uppercase tracking-wider text-nc">What will happen</div>
              <ul className="ml-5 mt-1 list-disc space-y-1">{(o.what_happens ?? [o.headline]).map((w) => <li key={w}>{w}</li>)}</ul>
              {Object.keys(breakdown).length > 0 && (
                <table className="mt-3 w-full max-w-lg text-xs">
                  <tbody>
                    {Object.entries(breakdown).sort((x, y) => y[1] - x[1]).map(([k, v]) => (
                      <tr key={k} className="border-t border-line"><td className="py-1">{NICE[k] ?? k}</td>
                        <td className="w-40 py-1"><div className="h-1.5 rounded bg-accent/70" style={{ width: `${total ? (v / total) * 100 : 0}%` }} /></td>
                        <td className="num py-1 text-right">{inr(v)}</td></tr>
                    ))}
                    {unpriced.map((u) => <tr key={u} className="border-t border-line text-review"><td className="py-1">{NICE[u] ?? u}</td><td /><td className="py-1 text-right">not priced: enter the rate</td></tr>)}
                  </tbody>
                </table>
              )}
              {o.dims && Object.keys(o.dims).length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2 text-xs">{Object.entries(o.dims).map(([k, v]) => {
                  const f = schema.fields.find((x) => x.key === k);
                  return <span key={k} className="rounded bg-paper px-2 py-1">{f?.label ?? k}: <b className="num">{fmt(v)}</b> {f?.unit === "-" ? "" : f?.unit}</span>;
                })}</div>
              )}
              {(o.status === "inputs" || o.status === "ground" || o.status === "no") && o.reasons.length > 0 && <ul className="ml-5 mt-2 list-disc text-xs text-steel">{o.reasons.slice(0, 4).map((r) => <li key={r}>{r}</li>)}</ul>}
              {o.input && o.method !== pick?.method && <button type="button" onClick={() => onPick(o)} className="mt-3 rounded-lg border border-accent px-3 py-1.5 text-xs font-semibold text-accent hover:bg-accent/5">Use this option</button>}
            </div>
          </details>
        ))}
      </div>

      <div className="rounded-xl border border-line p-4">
        <h4 className="font-semibold">Rates (change any, then recalculate)</h4>
        <div className="mt-3 grid gap-x-6 gap-y-3 md:grid-cols-2">
          {rateItems.map((r) => (
            <label key={r.key} className="block">
              <span className="text-xs font-medium">{r.q}</span>
              <div className="mt-1"><Num v={rates[r.key]} set={(x) => setRates((s) => ({ ...s, [r.key]: x }))} unit={r.unit} placeholder={r.default == null ? "not priced" : String(r.default)} /></div>
              <span className="text-[10px] leading-snug text-steel">{r.default != null ? `Suggested ${inr(Number(r.default))}: ${r.source}` : r.note}</span>
            </label>
          ))}
        </div>
        <button type="button" onClick={reprice} disabled={!!busy} className="mt-4 rounded-lg bg-accent px-5 py-2 text-sm font-semibold text-white disabled:opacity-40">{busy === "price" ? "Recalculating…" : "Recalculate costs"}</button>
      </div>

      <div className="rounded-xl border border-line p-4">
        <h4 className="font-semibold">Search again for the lowest-cost sizes of the current design ({adv.options.find((o) => o.method === m)?.label ?? m})</h4>
        <p className="mt-1 text-xs text-steel">Set the smallest and largest size the search may use, or untick a size to keep it fixed. Empty means the code or practical range. Suggested ranges are shown.</p>
        <table className="mt-3 w-full text-sm">
          <thead><tr className="text-left text-xs text-steel"><th className="pb-1">Size</th><th className="pb-1">Now</th><th className="pb-1">Search may change it</th><th className="pb-1">Smallest</th><th className="pb-1">Largest</th></tr></thead>
          <tbody>{vars.map((f) => {
            const l = lim[f.key];
            const upd = (p: Partial<typeof l>) => setLim((s) => ({ ...s, [f.key]: { ...s[f.key], ...p } }));
            return (
              <tr key={f.key} className="border-t border-line">
                <td className="py-1.5 pr-2">{f.label}</td>
                <td className="num py-1.5 pr-2">{String(inp.values[f.key]?.value ?? "")} {f.unit === "-" ? "" : f.unit}</td>
                <td className="py-1.5"><input type="checkbox" checked={l.allowed} onChange={(e) => upd({ allowed: e.target.checked })} className="h-4 w-4" /></td>
                <td className="py-1.5 pr-2"><input value={l.min} disabled={!l.allowed} onChange={(e) => upd({ min: e.target.value })} placeholder={String(f.bounds?.[0] ?? "")} className="num w-24 rounded border border-line px-2 py-1 disabled:opacity-40" /></td>
                <td className="py-1.5"><input value={l.max} disabled={!l.allowed} onChange={(e) => upd({ max: e.target.value })} placeholder={String(f.bounds?.[1] ?? "")} className="num w-24 rounded border border-line px-2 py-1 disabled:opacity-40" /></td>
              </tr>
            );
          })}</tbody>
        </table>
        <button type="button" onClick={research} disabled={!!busy} className="mt-4 rounded-lg bg-accent px-5 py-2 text-sm font-semibold text-white disabled:opacity-40">{busy === "opt" ? "Searching… (up to a minute)" : "Find the lowest-cost sizes"}</button>
      </div>
      {msg && <p className="rounded-lg bg-pass-bg px-4 py-2 text-sm text-pass">{msg}</p>}
    </div>
  );
}

function ZoneSketch({ z }: { z: NonNullable<ImprovementGuide["zone"]> }) {
  const W = 640, H = 250, pad = 40;
  const sx = (W - 2 * pad) / z.diameter;
  const depthAll = Math.max(z.thickness - z.top_level + 3, 4);
  const sy = Math.min((H - 70) / depthAll, sx * 3);
  const X = (r: number) => W / 2 + r * sx, Y = (y: number) => 40 + (2.5 - y) * sy;
  const rt = z.tank_diameter / 2, rf = z.outer_foundation_diameter / 2;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full rounded-lg border border-line bg-[#f7f9fc]">
      <rect x={0} y={Y(0)} width={W} height={H - Y(0)} fill="#e9d8bf" />
      <rect x={X(-z.radius)} y={Y(z.top_level)} width={z.diameter * sx} height={z.thickness * sy} fill="#7fd1a3" fillOpacity={0.75} stroke="#14733f" strokeDasharray="5 3" />
      <rect x={X(-rf)} y={Y(z.top_level) - 8} width={2 * rf * sx} height={8} fill="#8a96a8" />
      <rect x={X(-rt)} y={Y(2.4)} width={2 * rt * sx} height={Y(z.top_level) - 8 - Y(2.4)} fill="#3b82c4" fillOpacity={0.25} stroke="#1f5fa0" />
      <line x1={0} x2={W} y1={Y(0)} y2={Y(0)} stroke="#6b4f2a" />
      <text x={6} y={Y(0) - 4} fontSize={10} fill="#6b4f2a">Ground level ±0.000</text>
      <text x={W / 2} y={Y(1.2)} fontSize={11} textAnchor="middle" fill="#1f5fa0">Tank Ø {z.tank_diameter.toFixed(2)} m</text>
      <text x={W / 2} y={Y(z.top_level) + (z.thickness * sy) / 2 + 4} fontSize={12} fontWeight={700} textAnchor="middle" fill="#14733f">Treated zone Ø {z.diameter.toFixed(2)} m × {z.thickness.toFixed(2)} m deep = {Math.round(z.volume).toLocaleString("en-IN")} m³</text>
      <line x1={X(-z.radius)} x2={X(z.radius)} y1={H - 14} y2={H - 14} stroke="#b45309" markerEnd="url(#a)" markerStart="url(#a)" />
      <text x={W / 2} y={H - 18} fontSize={10} textAnchor="middle" fill="#b45309">{z.diameter.toFixed(2)} m (foundation Ø {z.outer_foundation_diameter.toFixed(2)} m + {z.beyond_edge.toFixed(2)} m each side)</text>
      <line x1={X(z.radius) + 12} x2={X(z.radius) + 12} y1={Y(z.top_level)} y2={Y(z.bottom_level)} stroke="#b45309" markerEnd="url(#a)" markerStart="url(#a)" />
      <text x={X(z.radius) + 16} y={Y(z.top_level) + 10} fontSize={10} fill="#b45309">{z.top_level >= 0 ? "+" : ""}{z.top_level.toFixed(3)} m</text>
      <text x={X(z.radius) + 16} y={Y(z.bottom_level)} fontSize={10} fill="#b45309">{z.bottom_level.toFixed(3)} m</text>
      <defs><marker id="a" viewBox="0 0 10 10" refX={5} refY={5} markerWidth={5} markerHeight={5} orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#b45309" /></marker></defs>
    </svg>
  );
}

function GroundGuide({ base, inp, improvement }: { base: ImprovementGuide; inp: DesignInput; improvement?: AdvisorOption["improvement"] }) {
  const [g, setG] = useState<ImprovementGuide>(base);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true; setBusy(true);
    api.improvementGuide(inp, improvement).then((x) => { if (live) setG(x); }).catch(() => {}).finally(() => live && setBusy(false));
    return () => { live = false; };
  }, [inp, improvement]);
  const z = g.zone;
  return (
    <div className="space-y-7">
      {busy && <p className="text-xs text-steel">Working out the exact numbers for the current design…</p>}
      <div className="rounded-xl border border-review/30 bg-review-bg p-4">
        <h3 className="font-semibold text-review">What the improved ground must achieve</h3>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">{g.targets.map((t) => <li key={t}>{t}</li>)}</ul>
      </div>

      {g.compare && g.compare.length > 0 && (
        <div>
          <h3 className="font-semibold">How much is missing on the present ground</h3>
          <p className="mt-1 text-sm text-steel">The same foundation checked twice: on the ground as it is now, and on the improved ground. The pressures stay the same; what changes is what the ground can take and how much it settles.</p>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead><tr className="text-left text-xs text-steel">
                <th className="pb-2 pr-3">Item</th><th className="pb-2 pr-3 text-right">Present ground</th><th className="pb-2 pr-3 text-right">Limit now</th>
                <th className="pb-2 pr-3 text-right">Short by</th><th className="pb-2 pr-3 text-right">Improved ground</th><th className="pb-2 text-right">Limit after</th></tr></thead>
              <tbody>{g.compare.map((r) => (
                <tr key={r.item} className="border-t border-line">
                  <td className="py-2 pr-3">{r.item}</td>
                  <td className={`num py-2 pr-3 text-right ${r.ok_now ? "" : "font-semibold text-fail"}`}>{fmt(r.now)} {r.unit}</td>
                  <td className="num py-2 pr-3 text-right text-steel">{r.limit_now != null ? `${fmt(r.limit_now)} ${r.unit}` : r.item.startsWith("Net") ? "–" : ""}</td>
                  <td className="num py-2 pr-3 text-right">{r.short > 0 ? <span className="rounded bg-fail-bg px-1.5 py-0.5 text-fail">{fmt(r.short)} {r.unit}{r.limit_now ? ` (${Math.round((r.short / r.limit_now) * 100)}%)` : ""}</span> : <span className="text-pass">none</span>}</td>
                  <td className="num py-2 pr-3 text-right font-semibold text-pass">{fmt(r.after)} {r.unit}</td>
                  <td className="num py-2 text-right text-steel">{fmt(r.needed)} {r.unit}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </div>
      )}

      {g.soil && g.soil.length > 0 && (
        <div>
          <h3 className="font-semibold">Soil properties the treatment must reach</h3>
          <table className="mt-3 w-full max-w-3xl text-sm">
            <thead><tr className="text-left text-xs text-steel"><th className="pb-2 pr-3">Layer</th><th className="pb-2 pr-3">Property</th><th className="pb-2 pr-3 text-right">Now</th><th className="pb-2 pr-3 text-right">Needed</th><th className="pb-2">Change</th></tr></thead>
            <tbody>{g.soil.map((r) => (
              <tr key={r.layer + r.item} className="border-t border-line">
                <td className="py-2 pr-3">{r.layer}</td><td className="py-2 pr-3">{r.item}</td>
                <td className="num py-2 pr-3 text-right">{fmt(r.now)} {r.unit === "-" ? "" : r.unit}</td>
                <td className="num py-2 pr-3 text-right font-semibold text-pass">{fmt(r.needed)} {r.unit === "-" ? "" : r.unit}</td>
                <td className="py-2 text-xs text-steel">{r.change} (settlement improvement factor)</td>
              </tr>))}</tbody>
          </table>
        </div>
      )}

      {z && (
        <div>
          <h3 className="font-semibold">Zone to treat (exact measurements)</h3>
          <div className="mt-3 grid gap-4 lg:grid-cols-[1.4fr_1fr]">
            <ZoneSketch z={z} />
            <table className="text-sm">
              <tbody>
                {([["Diameter of treated zone", `${z.diameter.toFixed(2)} m`], ["Plan area", `${z.area.toFixed(1)} m²`],
                  ["Tank diameter", `${z.tank_diameter.toFixed(2)} m`], ["Outer diameter of the foundation", `${z.outer_foundation_diameter.toFixed(2)} m`],
                  ["Extends beyond the foundation edge", `${z.beyond_edge.toFixed(2)} m each side`],
                  ["Top of treated zone", `${z.top_level >= 0 ? "+" : ""}${z.top_level.toFixed(3)} m (founding level)`],
                  ["Bottom of treated zone", `${z.bottom_level.toFixed(3)} m`], ["Treated thickness", `${z.thickness.toFixed(2)} m`],
                  ["Treated volume", `${Math.round(z.volume).toLocaleString("en-IN")} m³`]] as [string, string][]).map(([k, v]) => (
                  <tr key={k} className="border-t border-line"><td className="py-1.5 pr-3 text-steel">{k}</td><td className="num py-1.5 text-right font-medium">{v}</td></tr>
                ))}
                <tr className="border-t border-line"><td colSpan={2} className="py-1.5 text-xs text-steel">Depth: {z.depth_basis}. {z.note} Levels from ground level (FGL ±0.000).</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div>
        <h3 className="font-semibold">Ways to do it, with the quantities for this tank</h3>
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          {g.methods.map((m) => (
            <div key={m.name} className="rounded-xl border border-line p-4">
              <div className="flex items-baseline justify-between gap-2"><span className="font-medium">{m.name}</span><span className="shrink-0 rounded bg-paper px-2 py-0.5 text-[11px] text-steel">{m.code}</span></div>
              <p className="mt-1.5 text-sm text-steel">{m.what}</p>
              <p className="mt-1.5 text-xs text-nc">{m.when}</p>
              {m.quantities && m.quantities.length > 0 && (
                <table className="mt-3 w-full text-xs"><tbody>{m.quantities.map((q) => (
                  <tr key={q.label} className="border-t border-line align-top"><td className="py-1.5 pr-2 font-medium">{q.label}</td><td className="py-1.5 text-steel">{q.value}</td></tr>
                ))}</tbody></table>
              )}
            </div>
          ))}
        </div>
      </div>

      <div>
        <h3 className="font-semibold">Step by step</h3>
        <ol className="mt-3 space-y-3">
          {g.steps.map((s, i) => (
            <li key={s.title} className="flex gap-3">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-accent text-xs font-semibold text-white">{i + 1}</span>
              <div><div className="text-sm font-medium">{s.title}</div><div className="text-sm text-steel">{s.text}</div></div>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

const KIND_UI: Record<string, { t: string; cls: string }> = {
  indian: { t: "Indian standard", cls: "bg-[#e6f4ea] text-[#1f7a4d]" }, user: { t: "Your value", cls: "bg-[#e8f0fb] text-accent" },
  international: { t: "International", cls: "bg-[#f1e9fb] text-[#6b3fa0]" }, project: { t: "Project", cls: "bg-paper text-ink" },
  assumption: { t: "Assumed", cls: "bg-review-bg text-review" },
};

type Direct = { values: Record<string, number | string | null>; courses?: Record<string, number>[] };
function ValuesTab({ res, inp, schema, ov, onRecheck, onRedesign }: {
  res: QuickStartResult; inp?: DesignInput; schema: Schema; ov: Record<string, number | string>;
  onRecheck: (o: Record<string, number | string>, direct?: Direct) => Promise<void>;
  onRedesign: (o: Record<string, number | string>) => Promise<void>;
}) {
  const rows = res.defaults ?? [];
  // the design's own inputs not in the table above, and the optional inputs it does not use yet
  const method = inp?.meta.method ?? "";
  const inTable = new Set(rows.map((r) => r.key));
  const usable = schema.fields.filter((f) => (!f.methods?.length || f.methods.includes(method)) && !inTable.has(f.key)
    && !["rate_anchor", "rate_pile", "rate_improve"].includes(f.key));
  const given = usable.filter((f) => inp?.values[f.key] !== undefined && inp.values[f.key].value !== null && inp.values[f.key].value !== "");
  const optional = usable.filter((f) => !given.includes(f));
  const [dd, setDd] = useState<Record<string, string>>({});
  const dshown = (k: string) => (dd[k] !== undefined ? dd[k] : String(inp?.values[k]?.value ?? ""));
  const dchanged = usable.filter((f) => dd[f.key] !== undefined && dd[f.key] !== String(inp?.values[f.key]?.value ?? ""));
  const baseCourses = (inp?.shell_courses?.rows ?? []).map((r) => ({ height_m: Number(r.height_m), thickness_mm: Number(r.thickness_mm), ca_mm: Number(r.ca_mm ?? 0) }));
  const [crs, setCrs] = useState<{ height_m: number; thickness_mm: number; ca_mm: number }[] | null>(null);
  const courses = crs ?? baseCourses;
  const cSum = courses.reduce((t, r) => t + (Number(r.height_m) || 0), 0);
  const hShell = Number(inp?.values.H_shell?.value ?? 0);
  const cBad = crs !== null && Math.abs(cSum - hShell) > 0.01;
  const direct = (): Direct => {
    const values: Record<string, number | string | null> = {};
    for (const f of dchanged) {
      const t = dd[f.key].trim();
      values[f.key] = t === "" ? null : f.kind === "choice" || Number.isNaN(Number(t)) ? t : Number(t);
    }
    return { values, courses: crs ?? undefined };
  };
  const dbad = dchanged.filter((f) => f.kind !== "choice" && dd[f.key].trim() !== "" && !Number.isFinite(Number(dd[f.key])));
  const choices = schema.quickstart.standard_choices ?? {};
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<"check" | "design" | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  const [filter, setFilter] = useState<string>("all");
  const field = (k: string) => schema.fields.find((f) => f.key === k);
  const shown = (r: QuickStartDefault) => (draft[r.key] !== undefined ? draft[r.key] : String(r.value));
  const changed = rows.filter((r) => draft[r.key] !== undefined && draft[r.key] !== String(r.value));
  const next = () => {
    const o: Record<string, number | string> = { ...ov };
    for (const r of changed) {
      const t = draft[r.key];
      o[r.key] = typeof r.value === "number" ? Number(t) : t;
    }
    return o;
  };
  const bad = changed.filter((r) => typeof r.value === "number" && !Number.isFinite(Number(draft[r.key])));
  const go = async (kind: "check" | "design") => {
    setBusy(kind); setMsg(null);
    try {
      const o = next();
      const dir = direct();
      if (kind === "design") for (const [k, v] of Object.entries(dir.values)) if (v !== null) o[k] = v;
      await (kind === "check" ? onRecheck(o, dir) : onRedesign(o));
      setDraft({}); setDd({}); setCrs(null);
      setMsg({ ok: true, t: kind === "check" ? "Re-checked: the checks, 3D model, readiness and downloads now use these values with the same sizes."
        : "Redesigned: every foundation type was sized again with these values; the result page shows the new recommendation." });
    } catch (e) { setMsg({ ok: false, t: (e as Error).message }); } finally { setBusy(null); }
  };
  const counts = rows.reduce<Record<string, number>>((m, r) => { const k = r.standard?.kind ?? "assumption"; m[k] = (m[k] ?? 0) + 1; return m; }, {});
  const pickChoice = (c: StandardChoice) => setDraft((d) => {
    const n = { ...d };
    for (const [k, v] of Object.entries(c.values)) n[k] = String(v);
    return n;
  });
  const intl = rows.filter((r) => r.standard?.kind === "international");
  const notes = [...new Set(intl.map((r) => r.standard!.note))];
  return (
    <div>
      <p className="mb-3 text-sm text-steel">Every value the design used, with its source. Change any value, then <b>Re-check</b> (same sizes) or <b>Redesign</b> (sizes found again).
        Values that depend on a changed one are recalculated (for example the allowable anchor tension from the bolt grade and size, the IS 3370 permissible tension from the concrete grade).
        Units are SI, as in the IS codes (1 MPa = 1 N/mm²).</p>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
        {(["all", "indian", "user", "international", "project", "assumption"] as const).map((k) => (
          <button key={k} type="button" onClick={() => setFilter(k)}
            className={`rounded-full px-2.5 py-1 font-medium ring-1 ring-line ${filter === k ? "bg-ink text-white" : k === "all" ? "bg-white" : KIND_UI[k].cls}`}>
            {k === "all" ? `All (${rows.length})` : `${KIND_UI[k].t} (${counts[k] ?? 0})`}</button>
        ))}
      </div>
      {notes.length > 0 && (filter === "all" || filter === "international") && (
        <div className="mb-4 rounded-lg border border-[#d9c8ef] bg-[#faf6ff] p-3 text-xs">
          <div className="mb-1 font-semibold text-[#6b3fa0]">Where an international code is used, and why</div>
          <ul className="ml-4 list-disc space-y-0.5">{notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </div>
      )}
      {res.notes && res.notes.length > 0 && <ul className="mb-4 list-disc space-y-1 rounded-lg bg-review-bg py-2 pl-8 pr-3 text-xs text-review">{res.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      <table className="w-full text-sm">
        <tbody>
          {rows.filter((r) => filter === "all" || (r.standard?.kind ?? "assumption") === filter).map((d, i, arr) => {
            const f = field(d.key);
            const ch = draft[d.key] !== undefined && draft[d.key] !== String(d.value);
            const kind = d.standard?.kind ?? "assumption";
            const opts = d.choice ? choices[d.choice] ?? [] : [];
            const curChoice = opts.findIndex((c) => Object.entries(c.values).every(([k, v]) => {
              const row = rows.find((x) => x.key === k);
              return row && Number(row.key === d.key ? shown(d) : shown(row)) === v;
            }));
            return (
              <Fragment key={d.key}>
                {(i === 0 || arr[i - 1].group !== d.group) && <tr><td colSpan={4} className="pt-4 text-[11px] font-semibold uppercase tracking-wider text-nc">{d.group}</td></tr>}
                <tr className={`border-t border-line align-top ${ch ? "bg-[#fffbeb]" : ""}`}>
                  <td className="py-1.5 pr-3">{d.label}{inp && inp.values[d.key] && String(inp.values[d.key].value) !== String(d.value) && !ch &&
                    <div className="text-[10px] text-steel">design uses {String(inp.values[d.key].value)}</div>}</td>
                  <td className="w-44 py-1 pr-2">
                    {f?.kind === "choice" && f.choices?.length ? (
                      <select value={shown(d)} onChange={(e) => setDraft((x) => ({ ...x, [d.key]: e.target.value }))}
                        className={`w-full rounded border px-2 py-1 text-sm ${ch ? "border-review" : "border-line"}`}>
                        {[...new Set([String(d.value), ...f.choices])].map((c) => <option key={c} value={c}>{c}</option>)}
                      </select>
                    ) : (
                      <div className={`flex items-center overflow-hidden rounded border ${ch ? "border-review" : "border-line"} bg-white`}>
                        <input value={shown(d)} onChange={(e) => setDraft((x) => ({ ...x, [d.key]: e.target.value.replace(",", ".") }))}
                          inputMode={typeof d.value === "number" ? "decimal" : "text"} className="num w-full px-2 py-1 text-right text-sm" />
                        {d.unit && d.unit !== "-" && <span className="border-l border-line bg-paper px-1.5 py-1 text-[11px] text-steel">{d.unit}</span>}
                      </div>
                    )}
                  </td>
                  <td className="w-44 py-1 pr-2">
                    {opts.length > 0 && (
                      <select value={curChoice >= 0 ? String(curChoice) : ""} onChange={(e) => e.target.value !== "" && pickChoice(opts[Number(e.target.value)])}
                        className="w-full rounded border border-[#1f7a4d]/40 bg-[#f3faf5] px-1.5 py-1 text-[11px] text-[#1f7a4d]" title="Pick an Indian standard grade">
                        <option value="">Other / custom value</option>
                        {opts.map((c, j) => <option key={c.label} value={j}>{c.label}</option>)}
                      </select>
                    )}
                  </td>
                  <td className="py-1.5 text-xs text-steel">
                    <span className={`mr-1.5 inline-block rounded px-1.5 py-0.5 text-[10px] font-semibold ${KIND_UI[kind].cls}`}>{kind === "indian" || kind === "international" ? d.standard?.code : KIND_UI[kind].t}</span>
                    {d.basis}
                    {ch && <button type="button" className="ml-2 text-accent hover:underline" onClick={() => setDraft((x) => { const n = { ...x }; delete n[d.key]; return n; })}>undo</button>}
                  </td>
                </tr>
              </Fragment>
            );
          })}
        </tbody>
      </table>

      {inp && (
        <div className="mt-8">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-nc">Shell courses (from the bottom)</h4>
          <table className="mt-2 text-sm">
            <thead className="text-left text-[11px] text-steel"><tr><th className="pr-3">Course</th><th className="pr-2">Height (m)</th><th className="pr-2">Thickness (mm)</th><th className="pr-2">Corrosion allowance (mm)</th><th /></tr></thead>
            <tbody>{courses.map((r, i) => (
              <tr key={i}>
                <td className="pr-3 text-steel">{i + 1}</td>
                {(["height_m", "thickness_mm", "ca_mm"] as const).map((k) => (
                  <td key={k} className="py-0.5 pr-2"><input value={String(r[k])} inputMode="decimal"
                    onChange={(e) => { const n = courses.map((x) => ({ ...x })); n[i][k] = Number(e.target.value.replace(",", ".")) as never; setCrs(n); }}
                    className={`num w-24 rounded border px-2 py-1 text-right ${crs && crs[i]?.[k] !== baseCourses[i]?.[k] ? "border-review bg-[#fffbeb]" : "border-line"}`} /></td>
                ))}
                <td><button type="button" className="text-xs text-steel hover:text-fail" onClick={() => setCrs(courses.filter((_, j) => j !== i))}>remove</button></td>
              </tr>
            ))}</tbody>
          </table>
          <div className="mt-1 flex items-center gap-3 text-xs">
            <button type="button" className="text-accent hover:underline" onClick={() => setCrs([...courses, { height_m: 1.5, thickness_mm: 6, ca_mm: 0 }])}>+ Add a course</button>
            <span className={cBad ? "text-fail" : "text-steel"}>Sum {cSum.toFixed(3)} m{hShell ? ` · shell height ${hShell} m` : ""}{cBad ? ": the courses must add up to the shell height" : ""}</span>
            {crs && <button type="button" className="text-steel hover:underline" onClick={() => setCrs(null)}>undo</button>}
          </div>
        </div>
      )}

      {inp && [["Inputs of this design", given], ["Optional inputs (empty: not used, or the default applies)", optional]].map(([title, list]) => (list as typeof usable).length > 0 && (
        <div key={title as string} className="mt-8">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-nc">{title as string}</h4>
          <table className="mt-2 w-full text-sm"><tbody>
            {(list as typeof usable).map((f) => {
              const ch = dd[f.key] !== undefined && dd[f.key] !== String(inp.values[f.key]?.value ?? "");
              return (
                <tr key={f.key} className={`border-t border-line align-top ${ch ? "bg-[#fffbeb]" : ""}`}>
                  <td className="py-1.5 pr-3">{f.label}{f.help && <div className="text-[10px] text-steel">{f.help}</div>}</td>
                  <td className="w-44 py-1 pr-2">
                    {f.kind === "choice" && f.choices?.length ? (
                      <select value={dshown(f.key)} onChange={(e) => setDd((x) => ({ ...x, [f.key]: e.target.value }))}
                        className={`w-full rounded border px-2 py-1 text-sm ${ch ? "border-review" : "border-line"}`}>
                        <option value="">(not set)</option>{f.choices.map((c) => <option key={c} value={c}>{c}</option>)}
                      </select>
                    ) : (
                      <div className={`flex items-center overflow-hidden rounded border ${ch ? "border-review" : "border-line"} bg-white`}>
                        <input value={dshown(f.key)} placeholder="not set" onChange={(e) => setDd((x) => ({ ...x, [f.key]: e.target.value.replace(",", ".") }))}
                          inputMode="decimal" className="num w-full px-2 py-1 text-right text-sm" />
                        {f.unit && f.unit !== "-" && <span className="border-l border-line bg-paper px-1.5 py-1 text-[11px] text-steel">{f.unit}</span>}
                      </div>
                    )}
                  </td>
                  <td className="py-1.5 text-xs text-steel">{inp.values[f.key]?.source ?? ""}
                    {ch && <button type="button" className="ml-2 text-accent hover:underline" onClick={() => setDd((x) => { const n = { ...x }; delete n[f.key]; return n; })}>undo</button>}</td>
                </tr>
              );
            })}
          </tbody></table>
        </div>
      ))}
      <div className="sticky bottom-0 mt-4 flex flex-wrap items-center gap-3 border-t border-line bg-white py-3">
        <span className="text-sm">{changed.length + dchanged.length + (crs ? 1 : 0) ? `${changed.length + dchanged.length + (crs ? 1 : 0)} change${changed.length + dchanged.length + (crs ? 1 : 0) === 1 ? "" : "s"}` : Object.keys(ov).length ? `${Object.keys(ov).length} value(s) changed earlier are in use` : "No changes"}</span>
        <button type="button" disabled={!!busy || (!changed.length && !dchanged.length && !crs && !Object.keys(ov).length) || bad.length > 0 || dbad.length > 0 || cBad} onClick={() => go("check")}
          className="rounded-lg border border-accent px-4 py-2 text-sm font-semibold text-accent disabled:opacity-40">{busy === "check" ? "Re-checking…" : "Re-check this design"}</button>
        <button type="button" disabled={!!busy || (!changed.length && !dchanged.length && !Object.keys(ov).length) || bad.length > 0 || dbad.length > 0 || cBad} onClick={() => go("design")}
          title={crs ? "Shell course changes are used by Re-check" : undefined}
          className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">{busy === "design" ? "Redesigning… (1 to 3 minutes)" : "Redesign with these values"}</button>
        {(changed.length > 0 || dchanged.length > 0 || crs) && <button type="button" className="text-sm text-steel hover:underline" onClick={() => { setDraft({}); setDd({}); setCrs(null); }}>Undo all</button>}
        {(bad.length > 0 || dbad.length > 0) && <span className="text-sm text-fail">Not a number: {[...bad.map((r) => r.label), ...dbad.map((f) => f.label)].join(", ")}</span>}
      </div>
      {msg && <p className={`rounded-lg px-4 py-2 text-sm ${msg.ok ? "bg-pass-bg text-pass" : "bg-fail-bg text-fail"}`}>{msg.t}</p>}
    </div>
  );
}

const READY_UI: Record<string, string> = {
  ready: "bg-[#1f7a4d] text-white ring-[#1f7a4d]/30", confirm: "bg-white text-accent ring-accent/40",
  open: "bg-[#fff4dc] text-[#8a5a00] ring-[#8a5a00]/30", estimate: "bg-[#fff4dc] text-[#8a5a00] ring-[#8a5a00]/30",
  fail: "bg-fail-bg text-fail ring-fail/30",
};

const setVal = (inp: DesignInput, k: string, v: number | string, source: string): DesignInput => ({
  ...inp, values: { ...inp.values, [k]: { value: v, verified: false, source } },
});

function Readiness({ rd, inp, onRecheck }: { rd: NonNullable<RunResult["readiness"]>; inp: DesignInput; onRecheck: (i: DesignInput, g?: boolean) => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [plt, setPlt] = useState(String(inp.values.plt_sbc?.value ?? ""));
  const [liq, setLiq] = useState(String(inp.values.liq_fs?.value ?? ""));
  const go = async (next: DesignInput) => { setBusy(true); try { await onRecheck(next, false); } finally { setBusy(false); } };
  const conf = inp.meta.confirmations ?? {};
  const improved = String(inp.values.sbc_basis?.value ?? "") === "improved";
  const liqOpen = inp.values.liq_fs !== undefined || rd.items.some((i) => i.key === "confirm" && /liquefaction/i.test(i.detail));
  return (
    <div className="space-y-5">
      <div className={`rounded-xl px-5 py-4 ${rd.level === "ready" ? "bg-pass-bg" : rd.level === "fail" ? "bg-fail-bg" : "bg-review-bg"}`}>
        <div className={`text-xl font-bold ${rd.level === "ready" ? "text-pass" : rd.level === "fail" ? "text-fail" : "text-review"}`}>{rd.level === "ready" ? "✔ " : ""}{rd.badge}</div>
        <p className="mt-1 text-sm">{rd.note}</p>
      </div>
      <table className="w-full text-sm">
        <tbody>
          {rd.items.map((it) => (
            <tr key={it.key} className="border-t border-line align-top">
              <td className="w-8 py-2">{it.user
                ? <input type="checkbox" checked={!!conf[it.key]} disabled={busy} className="h-4 w-4 accent-[#1f7a4d]"
                    onChange={(e) => go({ ...inp, meta: { ...inp.meta, confirmations: { ...conf, [it.key]: e.target.checked } } })} />
                : <span className={`font-bold ${it.ok ? "text-pass" : "text-fail"}`}>{it.ok ? "✓" : "✗"}</span>}</td>
              <td className="py-2 pr-3 font-medium">{it.item}{it.user && <span className="ml-1 text-xs font-normal text-steel">(tick when true)</span>}</td>
              <td className="py-2 text-xs text-steel">{it.detail}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {(improved || liqOpen) && (
        <div className="rounded-xl border border-line p-4">
          <h4 className="font-semibold">Enter site results to close open items</h4>
          <div className="mt-3 grid gap-4 sm:grid-cols-2">
            {improved && (
              <Field label="Plate load test result on the improved ground" hint={`lowest net SBC proven (IS 1888); needs ≥ ${inp.values.sbc_net?.value} kPa`}>
                <div className="flex gap-2"><Num v={plt} set={setPlt} unit="kPa" />
                  <button type="button" disabled={busy || !plt} onClick={() => go(setVal(inp, "plt_sbc", Number(plt), "Plate load test result entered by the user"))}
                    className="rounded-lg bg-accent px-3 text-sm font-semibold text-white disabled:opacity-40">Check</button></div></Field>
            )}
            {liqOpen && (
              <Field label="Liquefaction study: lowest factor of safety" hint="IS 1893 Annex F, from SPT data; needs ≥ 1.0">
                <div className="flex gap-2"><Num v={liq} set={setLiq} />
                  <button type="button" disabled={busy || !liq} onClick={() => go(setVal(inp, "liq_fs", Number(liq), "Liquefaction study result entered by the user"))}
                    className="rounded-lg bg-accent px-3 text-sm font-semibold text-white disabled:opacity-40">Check</button></div></Field>
            )}
          </div>
        </div>
      )}
      <p className="text-xs text-steel">Estimated or presumptive inputs (soil without a report, estimated wind speed, estimated tank weights) keep the badge at
        ESTIMATE ONLY: use “Change answers” to enter the soil report and vendor values, or upload the documents. The badge follows the data and your
        confirmations; it is also printed on the PDF report.</p>
    </div>
  );
}

const HEIGHTS = ["wall_h_above", "wall_h_below"];
const ADV_EXTRA = ["fck", "cover", "Df", "pad_Df", "anchor_embedment", "anchor_abrg", "inner_proj", "soil_over_footing", "pcc_offset"];

function Advanced({ inp, schema, onRecheck, checks }: { inp: DesignInput; schema: Schema; onRecheck: (i: DesignInput, g?: boolean) => Promise<void>; checks: Check[] }) {
  const m = inp.meta.method;
  // ringwall height above and below ground (FGL): shown from wall height, founding depth and footing thickness
  // when not entered; entered, they set the wall height and the founding depth
  const geoH = (x: DesignInput): Record<string, number | null> => {
    const hw = val(x, "wall_h"), df = val(x, "Df");
    const strip = x.meta.method === "ringwall_strip";
    const dft = strip ? val(x, "footing_D") : 0;
    if (hw == null || df == null || dft == null) return {};
    const below = strip ? Math.max(df - dft, 0) : Math.min(df, hw);
    return { wall_h_below: +below.toFixed(4), wall_h_above: +(hw - below).toFixed(4) };
  };
  const cur = (k: string) => String(inp.values[k]?.value ?? (HEIGHTS.includes(k) ? geoH(inp)[k] ?? "" : ""));
  const fields = useMemo(() => {
    const f = schema.fields.filter((f) => (f.design_variable || ADV_EXTRA.includes(f.key) || HEIGHTS.includes(f.key))
      && (!f.methods?.length || f.methods.includes(m)) && f.kind !== "choice"
      && (inp.values[f.key] !== undefined || (HEIGHTS.includes(f.key) && geoH(inp)[f.key] != null)));
    return [...f.filter((x) => HEIGHTS.includes(x.key)), ...f.filter((x) => !HEIGHTS.includes(x.key))];
  }, [schema, m, inp]);
  const [vals, setVals] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.key, cur(f.key)])));
  const [busy, setBusy] = useState(false);
  const [before, setBefore] = useState<{ PASS: number; FAIL: number; NC: number } | null>(null);
  const cnt = (st: string) => checks.filter((c) => c.status === st).length;
  const changed = fields.filter((f) => vals[f.key] !== cur(f.key));
  const apply = async () => {
    setBusy(true);
    setBefore({ PASS: cnt("PASS"), FAIL: cnt("FAIL"), NC: cnt("NOT_CHECKED") });
    let next = inp;
    for (const f of changed) next = setVal(next, f.key, Number(vals[f.key]), "Changed by the user (Advanced measurements)");
    const hChanged = changed.some((f) => HEIGHTS.includes(f.key));
    if (hChanged) {
      // both heights are then the user's: the wall height and founding depth follow from them
      for (const k of HEIGHTS) next = setVal(next, k, Number(vals[k]), "Changed by the user (Advanced measurements)");
    } else if (changed.length) {
      // other measurements changed: the heights follow the geometry again
      const g = geoH(next);
      for (const k of HEIGHTS) if (g[k] != null) next = setVal(next, k, g[k] as number, "From the geometry (wall height, founding depth, footing thickness)");
    }
    try { await onRecheck(next, true); } finally { setBusy(false); }
  };
  const fails = checks.filter((c) => c.status === "FAIL");
  const errs = [...new Set(checks.filter((c) => c.status === "NOT_CHECKED" && /error:/.test(c.explanation?.headline ?? ""))
    .map((c) => (c.explanation?.headline ?? "").replace(/^.*error:\s*/, "")))];
  return (
    <div className="space-y-4">
      <p className="text-sm text-steel">Change any measurement of this design and re-check it. Every check, the 3D model, the readiness badge and the
        downloaded report use the changed values. Changed values are marked as yours in the report.</p>
      <div className="grid gap-x-6 gap-y-3 md:grid-cols-3">
        {fields.map((f) => {
          const ch = vals[f.key] !== cur(f.key);
          return (
            <label key={f.key} className="block">
              <span className="text-xs font-medium">{f.label}{ch && <span className="ml-1 text-review">● changed</span>}</span>
              <div className={`mt-1 flex items-center overflow-hidden rounded-lg border ${ch ? "border-review" : "border-line"} bg-white`}>
                <input inputMode="decimal" value={vals[f.key] ?? ""} onChange={(e) => setVals((x) => ({ ...x, [f.key]: e.target.value.replace(",", ".") }))}
                  className="num w-full px-3 py-2 text-sm" />
                {f.unit && f.unit !== "-" && <span className="border-l border-line bg-paper px-2 py-2 text-xs text-steel">{f.unit}</span>}
              </div>
              {f.bounds && <span className="text-[10px] text-nc">range {f.bounds[0]}–{f.bounds[1]}</span>}
            </label>
          );
        })}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={apply} disabled={busy || changed.length === 0}
          className="rounded-lg bg-accent px-5 py-2 text-sm font-semibold text-white disabled:opacity-40">{busy ? "Re-checking…" : `Re-check with ${changed.length} change${changed.length === 1 ? "" : "s"}`}</button>
        <button type="button" onClick={() => setVals(Object.fromEntries(fields.map((f) => [f.key, cur(f.key)])))}
          className="text-sm text-steel hover:underline">Undo unsaved changes</button>
        {before && !busy && <span className="text-sm">Before: {before.PASS} pass, {before.FAIL} fail, {before.NC} not checked → now: <b>{cnt("PASS")} pass, {fails.length} fail, {cnt("NOT_CHECKED")} not checked</b></span>}
      </div>
      {errs.length > 0 && (
        <div className="rounded-lg border border-review/40 bg-review-bg p-3 text-sm">
          <div className="font-medium text-review">These measurements do not fit together, so the checks below could not run</div>
          <ul className="ml-5 mt-1 list-disc text-xs">{errs.map((e) => <li key={e}>{e}</li>)}</ul>
        </div>
      )}
      {fails.length > 0 && (
        <div className="rounded-lg border border-fail/30 bg-fail-bg/40 p-3 text-sm">
          <div className="font-medium text-fail">Failing checks with these measurements</div>
          <ul className="ml-5 mt-1 list-disc text-xs">{fails.map((c) => <li key={c.check_id}>{c.name}: {fmt(c.demand)} vs {fmt(c.capacity)} {c.unit}{c.explanation?.actions?.[0] ? ` · fix: ${c.explanation.actions[0]}` : ""}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

/* --------------------------------------------------------------- the wizard */
export default function Wizard() {
  const [schema, setSchema] = useState<Schema | null>(null);
  const [engineMsg, setEngineMsg] = useState("Starting…");
  const [err, setErr] = useState<string | null>(null);
  const [step, setStep] = useState(0);
  const [a, setA] = useState<A>({ coast: "No", terrain: "Open country (category 2)", product: "Water", roof: "cone",
    hazard: "Hazardous / large release (SUG II)", life: "100 years", report: "No", gwt: "Shallow (at ground level)",
    improve: "Yes", pad: "1", Df: "1", material: "IS 2062 E250", piles: "No" });
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<QuickStartResult | null>(null);
  const [pick, setPick] = useState<AdvisorOption | null>(null);
  const [run, setRun] = useState<RunResult | null>(null);
  const [geom, setGeom] = useState<Geometry | null>(null);
  const [dl, setDl] = useState<string | null>(null);
  const [cur, setCur] = useState<DesignInput | null>(null);

  useEffect(() => (HOSTED ? onEngineProgress(setEngineMsg) : undefined), []);
  useEffect(() => { api.schema().then(setSchema).catch((e) => setErr(String(e?.message ?? e))); }, []);

  const set = (k: string, v: string) => setA((x) => ({ ...x, [k]: v }));
  const cities = schema?.quickstart.cities ?? [];
  const townList = useMemo(() => (schema?.quickstart.towns ?? []).map(toTown), [schema]);
  const town = useMemo(() => {
    const [nm, st] = (a.city ?? "").split(",").map((x) => x.trim());
    if (!nm) return undefined;
    const k = norm(nm);
    const hits = townList.filter((t) => (norm(t.a) === k || norm(t.n) === k) && (!st || t.s.toLowerCase() === st.toLowerCase()));
    return hits[0];
  }, [townList, a.city]);
  const city = findCity(cities, (a.city ?? "").split(",")[0]);
  const zoneKnown = !!(city?.zone || town?.z);
  const vbKnown = !!(city?.vb || town?.v);
  const examples = schema?.quickstart.examples ?? {};

  const need: Record<string, string[]> = {
    site: ["city", ...(a.city && !zoneKnown ? ["zone"] : []), ...(a.city && !vbKnown ? ["vb"] : [])],
    tank: ["D", "H", ...(a.product === "Other (enter density)" ? ["rho"] : [])],
    soil: a.report === "Yes" ? ["sbc", "es", "site"] : ["soil"],
    ground: [], cost: [], result: [],
  };
  const stepKey = STEPS[step].key;
  const missing = need[stepKey].filter((k) => !a[k]);

  const sendOf = (answers: A): A => {
    const send: A = { ...answers };
    if (!answers.zone_override) delete send.zone;
    if (!answers.vb_override) delete send.vb;
    return send;
  };
  const [ov, setOv] = useState<Record<string, number | string>>({});
  /** Values used, changed: re-check the current sizes with the new values. */
  const recheckValues = async (next: Record<string, number | string>, direct?: { values: Record<string, number | string | null>; courses?: Record<string, number>[] }) => {
    const r = await api.rebuild(sendOf(a), next);
    if (!r.ok || !r.input) throw new Error(r.message ?? "These values cannot be used");
    setOv(next);
    const base = cur ?? (pick?.input as DesignInput | undefined) ?? res?.input;
    if (!base) return;
    const dv = new Set(schema?.fields.filter((f) => f.design_variable).map((f) => f.key) ?? []);
    const improved = String(base.values.sbc_basis?.value ?? "") === "improved";
    const keepGround = improved && !("sbc_net" in next) && !("Es" in next) && !("gwt_depth" in next);
    const values = { ...base.values };
    for (const [k, v] of Object.entries(r.input.values)) {
      if (dv.has(k)) continue;
      if (keepGround && ["sbc_net", "sbc_basis", "Es"].includes(k)) continue;
      values[k] = v;
    }
    const merged: DesignInput = { ...base, values, soil_layers: keepGround ? base.soil_layers : r.input.soil_layers };
    for (const [k, v] of Object.entries(direct?.values ?? {})) {
      if (v === null) delete merged.values[k];
      else merged.values[k] = { value: v, verified: false, source: "Changed by you (Values used)" };
    }
    if (direct?.courses) merged.shell_courses = { rows: direct.courses, verified: false, source: "Changed by you (Values used)" };
    setRes((x) => (x ? { ...x, defaults: r.defaults, notes: r.notes } : x));
    await recheck(merged);
  };
  /** Values used, changed: size every foundation type again with the new values. */
  const redesignValues = async (next: Record<string, number | string>, reserve?: number) => {
    const r = await api.redesign(sendOf(a), next, reserve);
    if (!r.ok) throw new Error(r.message ?? "Could not redesign with these values");
    setOv(next);
    setRes(r);
    const best = r.advice?.options.find((o) => ["safe", "tank", "improve"].includes(o.status)) ?? r.advice?.options[0] ?? null;
    await choose(best, r);
  };

  const design = async (answers: A) => {
    setBusy(true); setErr(null); setRes(null); setRun(null); setGeom(null); setPick(null); setStep(STEPS.length - 1); setOv({});
    try {
      const send = sendOf(answers);
      const r = await api.quickstart(send);
      if (!r.ok) { setErr(r.message ?? "Could not design"); setStep(r.message?.includes("zone") || r.message?.includes("wind") ? 0 : 1); return; }
      setRes(r);
      // an example with fixed sizes (a design as issued) is shown first, exactly as given
      const best = r.advice?.options.find((o) => o.given) ?? r.advice?.options.find((o) => ["safe", "tank", "improve"].includes(o.status)) ?? r.advice?.options[0] ?? null;
      await choose(best, r);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const choose = async (o: AdvisorOption | null, r = res) => {
    setPick(o);
    const inp = (o?.input ?? r?.input) as DesignInput | undefined;
    if (!inp) return;
    setCur(inp);
    const [rr, gg] = await Promise.all([api.run(inp), api.geometry(inp)]);
    setRun(rr); setGeom(gg);
  };
  /** Re-check a changed design (Advanced measurements, results entered, confirmations). */
  const recheck = async (inp: DesignInput, geometryToo = true) => {
    setCur(inp);
    const [rr, gg] = await Promise.all([api.run(inp), geometryToo ? api.geometry(inp) : Promise.resolve(null)]);
    setRun(rr); if (gg) setGeom(gg);
  };
  const [dwg, setDwgState] = useState<DrawingDetails>(() => {
    try { return JSON.parse(localStorage.getItem("tf-drawing") || "{}") as DrawingDetails; } catch { return {}; }
  });
  const setDwg = (d: DrawingDetails) => {
    setDwgState(d);
    try { localStorage.setItem("tf-drawing", JSON.stringify(d)); } catch { /* storage may be unavailable */ }
  };
  const report = async (kind: "pdf" | "xlsx" | "dxf" | "sheets" | "calc") => {
    const base = (cur ?? pick?.input ?? res?.input) as DesignInput | undefined;
    if (!base) return;
    const inp = withDrawing(base, dwg);
    setDl(kind);
    try {
      // inside claude.ai the save button refuses .dxf, so the drawings come as a ZIP holding the .dxf
      const zip = kind === "dxf" && (await savesThroughClaude());
      const b = kind === "pdf" ? await api.reportPdf(inp) : kind === "sheets" ? await api.reportSheets(inp)
        : kind === "calc" ? await api.reportCalc(inp)
        : kind === "dxf" ? await (zip ? api.reportDxfZip(inp) : api.reportDxf(inp)) : await api.reportXlsx(inp);
      const ext = zip ? "zip" : kind === "sheets" || kind === "calc" ? "pdf" : kind;
      await download(b, `tank_foundation_${kind === "dxf" || kind === "sheets" ? "drawings_" : kind === "calc" ? "calculation_sheets_" : ""}${(a.city || "site").replace(/[^A-Za-z0-9]+/g, "_")}_D${a.D}m.${ext}`);
    } catch (e) { setErr((e as Error).message); } finally { setDl(null); }
  };

  // ------------------------------------------------------------ saved designs
  const [view, setView] = useState<"wizard" | "library">("wizard");
  const [saved, setSaved] = useState<Design | null>(null);
  const [opening, setOpening] = useState<string | null>(null);
  type SavedState = { a: A; ov: Record<string, number | string>; res: QuickStartResult; pickMethod: string | null;
    pickGiven: boolean; cur: DesignInput | null; dwg: DrawingDetails };
  const saveCurrent = async (f: { tank_tag: string; note: string; project_id: string; new_project: string; asNew: boolean; reports: boolean },
    progress: (t: string) => void): Promise<string> => {
    if (!res) throw new Error("Nothing to save yet");
    const inp = (cur ?? pick?.input ?? res.input) as DesignInput;
    let pid = f.project_id;
    if (f.new_project.trim()) {
      progress("Creating the project…");
      const pr: Project = { id: newId(), name: f.new_project.trim(), created_at: now() };
      await saveProject(pr); pid = pr.id;
    }
    const counts = { pass: 0, fail: 0, nc: 0 };
    for (const c of run?.checks ?? []) {
      if (c.status === "PASS") counts.pass++; else if (c.status === "FAIL") counts.fail++; else counts.nc++;
    }
    const keep = !f.asNew && saved;
    const meta: Design = {
      id: keep ? saved.id : newId(), project_id: pid, tank_tag: f.tank_tag.trim() || inp.meta.tank_id || "Untitled tank",
      title: `${pick?.label ?? inp.meta.method}${a.city ? `, ${a.city}` : ""}`, note: f.note,
      status: keep && saved.status_manual ? saved.status : statusFrom(run?.readiness?.level, counts.fail),
      status_manual: keep ? saved.status_manual : false, ...counts,
      method: inp.meta.method, method_name: pick?.label ?? inp.meta.method, D: Number(a.D) || null, H: Number(a.H) || null,
      city: a.city ?? "", created_at: keep ? saved.created_at : now(), updated_at: now(),
      state_key: keep ? saved.state_key : "", state_n: keep ? saved.state_n : 0, where: keep ? saved.where : undefined,
    };
    progress("Saving the design…");
    const state: SavedState = { a, ov, res, pickMethod: pick?.method ?? null, pickGiven: !!pick?.given, cur, dwg };
    const where = await saveDesign(meta, state);
    const rec = { ...meta, where };
    setSaved(rec);                       // the design is saved: a later save updates it, even if a report fails
    if (f.reports) {
      const di = withDrawing(inp, dwg);
      const tag = rec.tank_tag.replace(/[^A-Za-z0-9]+/g, "_");
      const jobs: [string, () => Promise<Blob>, string][] = [
        ["calculation report", () => api.reportPdf(di), `${tag}_calculation_report.pdf`],
        ["Excel", () => api.reportXlsx(di), `${tag}_calculation.xlsx`],
        ["AutoCAD drawings", () => api.reportDxfZip(di), `${tag}_drawings_dxf.zip`],
        ...(inp.meta.method === "ringwall_strip" ? [["calculation sheets", () => api.reportCalc(di), `${tag}_calculation_sheets.pdf`] as [string, () => Promise<Blob>, string]] : []),
        ...(ringwallSheets(inp) ? [["drawing sheets", () => api.reportSheets(di), `${tag}_drawing_sheets.pdf`] as [string, () => Promise<Blob>, string]] : []),
      ];
      for (const [label, make, name] of jobs) {
        progress(`Saving the ${label}…`);
        try { await addDoc(rec, await make(), name, "App report"); }
        catch (e) { throw new Error(`The design is saved, but the ${label} could not be saved as a document: ${(e as Error).message}`); }
      }
    }
    setSaved(rec);
    const { libraryWhere } = await import("@/lib/library");
    return where === "shared" ? "Saved in the shared library: everyone who opens this link can see it."
      : (await libraryWhere()) === "shared" ? "Saved in this browser only: saving into the shared library needs edit rights from the owner."
      : "Saved in this browser.";
  };
  const openSaved = async (d: Design) => {
    setOpening(d.id); setErr(null);
    try {
      const { loadState } = await import("@/lib/library");
      const st = await loadState<SavedState>(d);
      setA(st.a); setOv(st.ov ?? {}); setRes(st.res); setDwg(st.dwg ?? {});
      const o = st.res.advice?.options.find((x) => x.method === st.pickMethod && !!x.given === st.pickGiven)
        ?? st.res.advice?.options.find((x) => x.method === st.pickMethod) ?? null;
      setPick(o);
      const inp = st.cur ?? (o?.input as DesignInput | undefined) ?? st.res.input;
      setStep(STEPS.length - 1); setView("wizard"); setSaved(d);
      if (inp) await recheck(inp as DesignInput);
    } catch (e) { setErr(`Could not open the saved design: ${(e as Error).message}`); }
    finally { setOpening(null); }
  };

  if (!schema) return (
    <Shell>
      <div className="grid place-items-center py-32 text-center">
        <div className="h-10 w-10 animate-spin rounded-full border-4 border-accent/20 border-t-accent" />
        <p className="mt-4 text-sm text-steel">{err ?? `Loading the design engine… ${engineMsg}`}</p>
        <p className="mt-1 text-xs text-nc">The first load takes up to a minute; after that it is instant.</p>
      </div>
    </Shell>
  );

  const go = (i: number) => { setErr(null); setStep(i); };
  if (view === "library") return (
    <Shell onLibrary={() => setView("library")}>
      <Library onOpen={openSaved} onClose={() => setView("wizard")} openingId={opening} />
    </Shell>
  );
  return (
    <Shell onLibrary={() => setView("library")}>
      {/* progress */}
      <ol className="mb-8 grid grid-cols-6 gap-2">
        {STEPS.map((s, i) => (
          <li key={s.key}>
            <button type="button" disabled={i > step && !(i === 4 && res)} onClick={() => go(i)} className="w-full text-left disabled:cursor-default">
              <div className={`h-1.5 rounded-full ${i <= step ? "bg-accent" : "bg-line"}`} />
              <div className="mt-2 flex items-center gap-2">
                <span className={`grid h-6 w-6 place-items-center rounded-full text-xs font-semibold ${i < step ? "bg-accent text-white" : i === step ? "bg-accent/10 text-accent ring-2 ring-accent" : "bg-paper text-nc"}`}>{i < step ? "✓" : i + 1}</span>
                <span className="hidden sm:block"><span className="block text-sm font-semibold">{s.title}</span><span className="block text-xs text-steel">{s.sub}</span></span>
              </div>
            </button>
          </li>
        ))}
      </ol>

      {err && <div className="mb-4 rounded-lg border border-fail/30 bg-fail-bg px-4 py-3 text-sm text-fail">{err}</div>}

      {stepKey !== "result" && (
        <div className="mx-auto max-w-3xl rounded-2xl border border-line bg-white p-6 shadow-sm sm:p-8">
          {stepKey === "site" && (
            <div className="space-y-6">
              <Head t="Where will the tank be built?" s="The town sets the earthquake zone (IS 1893) and the wind speed (IS 875)." />
              {Object.keys(examples).length > 0 && (
                <div className="rounded-lg bg-paper px-4 py-3 text-sm">
                  <span className="text-steel">Try an example: </span>
                  {Object.entries(examples).map(([n, ex], i) => (
                    <button key={n} type="button" className={`font-medium text-accent hover:underline ${i ? "ml-3 border-l border-line pl-3" : ""}`}
                      onClick={() => { setA((x) => ({ ...x, _given: "", ...ex, city: ex.city || "Dahej (Bharuch)", zone_override: ex.zone ? "1" : "", vb_override: ex.vb ? "1" : "" })); }}>{n}</button>
                  ))}
                </div>
              )}
              <Upload onUse={(f) => setA((x) => applyFound(f, x))} />
              <Field label="Town or city" required><CitySearch towns={townList} value={a.city ?? ""}
                onChange={(v) => setA((x) => ({ ...x, city: v, ...(x.zone_override ? {} : { zone: "" }), ...(x.vb_override ? {} : { vb: "" }) }))} /></Field>
              {a.city && (town || city) && (
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="rounded-lg border border-line px-4 py-3">
                    <div className="text-xs text-steel">Earthquake zone (IS 1893)</div>
                    <div className="mt-0.5 text-lg font-semibold">Zone {a.zone_override ? a.zone : (city?.zone ?? town?.z)}</div>
                    <div className="text-xs text-steel">{a.zone_override ? "your choice" : (city?.zone || town?.zb === "list") ? "✓ printed in the IS 1893 town list" : "from the IS 1893 zone map at this town (higher zone taken near a boundary)"}</div>
                  </div>
                  <div className={`rounded-lg border px-4 py-3 ${!a.vb_override && !(city?.vb || town?.vb === "list") ? "border-review/50 bg-review-bg" : "border-line"}`}>
                    <div className="text-xs text-steel">Basic wind speed (IS 875)</div>
                    <div className="mt-0.5 text-lg font-semibold">{a.vb_override ? a.vb : (city?.vb ?? town?.v ?? "?")} m/s</div>
                    <div className="text-xs text-steel">{a.vb_override ? "your choice from the IS 875 map" : (city?.vb || town?.vb === "list") ? "✓ printed in IS 875 Annex A"
                      : <>Estimate: highest listed value within 300 km ({(town?.h ?? []).map((h) => `${h[0]} ${h[1]} m/s, ${h[2]} km`).join("; ")}). Confirm it on IS 875 Fig. 1.</>}</div>
                  </div>
                </div>
              )}
              {a.city && !(town || city) && (
                <div className="rounded-lg bg-review-bg px-4 py-3 text-sm text-review">“{a.city}” is not in the town list. Pick the nearest town from the list, or choose the zone and wind speed below from the code maps.</div>
              )}
              {a.city && (
                <details className="rounded-lg border border-line px-4 py-3" open={!zoneKnown || !vbKnown}>
                  <summary className="cursor-pointer text-sm font-medium">{zoneKnown && vbKnown ? "Change the zone or wind speed (read from the code maps)" : "Pick the zone and wind speed from the code maps"}</summary>
                  <div className="mt-3 space-y-4">
                    <Field label="Earthquake zone" hint="IS 1893 map">
                      <Choice cols={3} v={a.zone_override ? a.zone : ""} set={(x) => setA((y) => ({ ...y, zone: x, zone_override: "1" }))} options={["II", "III", "IV", "V"].map((z) => ({ key: z, title: `Zone ${z}`, hint: { II: "Low", III: "Moderate", IV: "High", V: "Very high" }[z] }))} /></Field>
                    <Field label="Basic wind speed" hint="IS 875 Fig. 1">
                      <Choice cols={3} v={a.vb_override ? a.vb : ""} set={(x) => setA((y) => ({ ...y, vb: x, vb_override: "1" }))} options={["33", "39", "44", "47", "50", "55"].map((z) => ({ key: z, title: `${z} m/s` }))} /></Field>
                  </div>
                </details>
              )}
              <Field label="Is the site within 60 km of a cyclone-prone coast?"><Choice v={a.coast} set={(x) => set("coast", x)} options={yesNo("East coast and Gujarat coast mainly", "Inland or calm coast")} /></Field>
              <Field label="What is around the site?">
                <Choice v={a.terrain} set={(x) => set("terrain", x)} options={[
                  { key: "Sea coast / flat open land (category 1)", title: "Open sea front / flat land", hint: "No obstructions" },
                  { key: "Open country (category 2)", title: "Open country", hint: "Scattered trees or sheds" },
                  { key: "Industrial area / suburbs (category 3)", title: "Industrial area", hint: "Many buildings around" },
                  { key: "City centre (category 4)", title: "City centre", hint: "Tall buildings around" }]} /></Field>
            </div>
          )}

          {stepKey === "tank" && (
            <div className="space-y-6">
              <Head t="Tell us about the tank" s="Plate thicknesses and weights are worked out from these (API 650) unless you have the vendor's numbers." />
              <div className="grid gap-4 sm:grid-cols-3">
                <Field label="Diameter" required><Num v={a.D} set={(x) => set("D", x)} unit="m" placeholder="e.g. 27" /></Field>
                <Field label="Shell height" required><Num v={a.H} set={(x) => set("H", x)} unit="m" placeholder="e.g. 20" /></Field>
                <Field label="Liquid height" hint="optional"><Num v={a.HL} set={(x) => set("HL", x)} unit="m" placeholder={a.H ? `${Math.max(Number(a.H) - 1, 0)}` : ""} /></Field>
              </div>
              <Field label="What will it store?"><Choice cols={3} v={a.product} set={(x) => set("product", x)} options={PRODUCTS.map((p) => ({ key: p, title: p }))} /></Field>
              {a.product === "Other (enter density)" && <Field label="Density" required><Num v={a.rho} set={(x) => set("rho", x)} unit="kg/m³" /></Field>}
              <Field label="How dangerous is the content if it leaks?">
                <Choice cols={3} v={a.hazard} set={(x) => set("hazard", x)} options={[
                  { key: "Ordinary (SUG I)", title: "Ordinary", hint: "Water, non-hazardous" },
                  { key: "Hazardous / large release (SUG II)", title: "Hazardous", hint: "Fuels, chemicals" },
                  { key: "Essential / toxic (SUG III)", title: "Toxic / essential", hint: "Toxic, or needed after a quake" }]} /></Field>
              <Field label="Roof"><Choice cols={3} v={a.roof} set={(x) => set("roof", x)} options={[{ key: "cone", title: "Cone roof" }, { key: "dome", title: "Dome roof" }, { key: "floating", title: "Floating roof" }]} /></Field>
              <details className="rounded-lg border border-line px-4 py-3">
                <summary className="cursor-pointer text-sm font-medium">I have the vendor's data (optional)</summary>
                <div className="mt-3 grid gap-4 sm:grid-cols-3">
                  <Field label="Empty weight"><Num v={a.empty_t} set={(x) => set("empty_t", x)} unit="t" /></Field>
                  <Field label="Operating weight"><Num v={a.operating_t} set={(x) => set("operating_t", x)} unit="t" /></Field>
                  <Field label="Hydrotest weight"><Num v={a.hydrotest_t} set={(x) => set("hydrotest_t", x)} unit="t" /></Field>
                  <Field label="Internal pressure"><Num v={a.pressure} set={(x) => set("pressure", x)} unit="kPa" /></Field>
                  <Field label="Total uplift as per tender"><Num v={a.uplift} set={(x) => set("uplift", x)} unit="kN" /></Field>
                  <Field label="Total uplift as per vendor report"><Num v={a.uplift_vendor} set={(x) => set("uplift_vendor", x)} unit="kN" /></Field>
                </div>
              </details>
            </div>
          )}

          {stepKey === "soil" && (
            <div className="space-y-6">
              <Head t="What is the ground like?" s="With a soil report we use its values. Without one we use the safe presumed values of IS 1904 for the soil type." />
              <Field label="Do you have a soil investigation report?"><Choice v={a.report} set={(x) => set("report", x)} options={yesNo("Enter 2 numbers from it", "Pick the soil type")} /></Field>
              {a.report === "Yes" ? (
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Net safe bearing capacity" required><Num v={a.sbc} set={(x) => set("sbc", x)} unit="kPa" /></Field>
                  <Field label="Soil modulus (Es)" required><Num v={a.es} set={(x) => set("es", x)} unit="kPa" /></Field>
                  <div className="sm:col-span-2"><Field label="How stiff is the soil?" required>
                    <Choice cols={3} v={a.site} set={(x) => set("site", x)} options={[
                      { key: "Rock / very dense soil (N > 50)", title: "Rock / very dense", hint: "SPT N above 50" },
                      { key: "Stiff soil (N 15-50)", title: "Stiff", hint: "SPT N 15 to 50" },
                      { key: "Soft soil (N < 15)", title: "Soft", hint: "SPT N below 15" }]} /></Field></div>
                </div>
              ) : (
                <Field label="Soil at the founding level" required><Choice cols={3} v={a.soil} set={(x) => set("soil", x)} options={SOIL_CARDS} /></Field>
              )}
              <Field label="Groundwater"><Choice v={a.gwt} set={(x) => set("gwt", x)} options={[
                { key: "Shallow (at ground level)", title: "High", hint: "Near the surface (safe assumption)" },
                { key: "Deep (more than 5 m down)", title: "Deep", hint: "More than 5 m down" }]} /></Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Top of tank pad above ground" hint="usual 1 m"><Num v={a.pad} set={(x) => set("pad", x)} unit="m" /></Field>
                <Field label="Founding depth below ground" hint="usual 1 m"><Num v={a.Df} set={(x) => set("Df", x)} unit="m" /></Field>
              </div>
            </div>
          )}

          {stepKey === "ground" && (
            <div className="space-y-6">
              <Head t="If the soil is too weak, can it be improved?" s="Stone columns, preloading or replacing weak soil let a simple ringwall work on poor ground. If not, the tank needs piles." />
              <Choice v={a.improve} set={(x) => set("improve", x)} options={yesNo("We tell you exactly how much and how to do it", "We look for a foundation that works without it")} />
              <Field label="Pile data available?" hint="only if piles are being considered">
                <Choice v={a.piles} set={(x) => set("piles", x)} options={yesNo("Enter pile size and capacities", "Skip piled options")} /></Field>
              {a.piles === "Yes" && (
                <div className="grid gap-4 sm:grid-cols-3">
                  {[["pile_dia", "Pile diameter", "m"], ["pile_length", "Pile length", "m"], ["pile_comp", "Safe compression", "kN"],
                    ["pile_tension", "Safe tension", "kN"], ["pile_lateral", "Safe lateral load", "kN"], ["pile_settlement", "Settlement at safe load", "mm"]].map(([k, l, u]) => (
                    <Field key={k} label={l} required><Num v={a[k]} set={(x) => set(k, x)} unit={u} /></Field>
                  ))}
                </div>
              )}

            </div>
          )}

          {stepKey === "cost" && <CostStep a={a} set={set} items={schema?.quickstart.items ?? []} />}

          <div className="mt-8 flex items-center justify-between border-t border-line pt-5">
            <button type="button" onClick={() => go(Math.max(step - 1, 0))} disabled={step === 0}
              className="rounded-lg px-4 py-2 text-sm font-medium text-steel hover:bg-paper disabled:invisible">← Back</button>
            <div className="flex items-center gap-3">
              {missing.length > 0 && <span className="text-xs text-fail">Fill the fields marked *</span>}
              {stepKey === "cost" ? (
                <button type="button" onClick={() => design(a)} disabled={busy}
                  className="rounded-lg bg-accent px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-[#163d6c] disabled:opacity-50">Design my foundation →</button>
              ) : (
                <button type="button" onClick={() => go(step + 1)} disabled={missing.length > 0}
                  className="rounded-lg bg-accent px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-[#163d6c] disabled:opacity-40">Next →</button>
              )}
            </div>
          </div>
        </div>
      )}

      {stepKey === "result" && (busy || !res) && (
        <div className="mx-auto max-w-xl rounded-2xl border border-line bg-white p-10 text-center shadow-sm">
          <div className="mx-auto h-12 w-12 animate-spin rounded-full border-4 border-accent/20 border-t-accent" />
          <h2 className="mt-5 text-lg font-semibold">Designing your foundation…</h2>
          <p className="mt-2 text-sm text-steel">Filling in the code values, then sizing and checking every foundation type. About a minute.</p>
        </div>
      )}

      {stepKey === "result" && res?.advice && !busy && (
        <Result res={res} pick={pick} run={run} geom={geom} onPick={(o) => choose(o)} onReport={report} dl={dl} dwg={dwg} setDwg={setDwg}
          cur={cur} onRecheck={recheck} schema={schema} ov={ov} onRecheckValues={recheckValues} onRedesignValues={redesignValues}
          onRestart={() => { setRes(null); setStep(0); setSaved(null); }} onEdit={() => go(2)}
          saved={saved} onSave={saveCurrent} onLibrary={() => setView("library")} />
      )}
    </Shell>
  );
}

function Head({ t, s }: { t: string; s: string }) {
  return <div><h2 className="text-xl font-semibold tracking-tight">{t}</h2><p className="mt-1 text-sm text-steel">{s}</p></div>;
}

function Shell({ children, onLibrary }: { children: React.ReactNode; onLibrary?: () => void }) {
  return (
    <div className="min-h-screen bg-gradient-to-b from-[#eef3f9] to-paper">
      <header className="border-b border-line bg-white/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-5 py-3">
          <svg viewBox="0 0 32 32" className="h-8 w-8"><rect x="6" y="6" width="20" height="16" rx="2" fill="#2f6fb5" /><path d="M6 8 Q16 2 26 8" fill="#24588f" /><rect x="3" y="22" width="26" height="4" rx="1" fill="#9aa3ab" /><rect x="3" y="26" width="26" height="3" fill="#c8763a" /></svg>
          <div>
            <div className="text-base font-semibold leading-tight">Tank Foundation Designer</div>
            <div className="text-xs text-steel">API 650 · IS 456 · IS 1893 · IS 875 · IS 6403 · IS 3370</div>
          </div>
          {onLibrary && <button type="button" onClick={onLibrary}
            className="ml-auto rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium hover:bg-paper">📁 My designs</button>}
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8">{children}</main>
    </div>
  );
}

function Result({ res, pick, run, geom, onPick, onReport, dl, onRestart, onEdit, cur, onRecheck, schema, ov, onRecheckValues, onRedesignValues, dwg, setDwg, saved, onSave, onLibrary }: {
  saved: Design | null; onLibrary: () => void;
  onSave: (f: { tank_tag: string; note: string; project_id: string; new_project: string; asNew: boolean; reports: boolean }, progress: (t: string) => void) => Promise<string>;
  res: QuickStartResult; pick: AdvisorOption | null; run: RunResult | null; geom: Geometry | null;
  onPick: (o: AdvisorOption) => void; onReport: (k: "pdf" | "xlsx" | "dxf" | "sheets" | "calc") => void; dl: string | null; onRestart: () => void; onEdit: () => void;
  dwg: DrawingDetails; setDwg: (d: DrawingDetails) => void;
  cur: DesignInput | null; onRecheck: (inp: DesignInput, geometryToo?: boolean) => Promise<void>; schema: Schema;
  ov: Record<string, number | string>; onRecheckValues: (o: Record<string, number | string>, direct?: Direct) => Promise<void>;
  onRedesignValues: (o: Record<string, number | string>, reserve?: number) => Promise<void>;
}) {
  // exact values that make each failing check pass: worked out once per design, on first use
  const fixCache = useRef<{ key: unknown; p: Promise<Suggestion[]> } | null>(null);
  const getFix = useCallback(async (id: string) => {
    const base = (cur ?? pick?.input ?? res.input) as DesignInput | undefined;
    if (!base) return undefined;
    if (!fixCache.current || fixCache.current.key !== base) fixCache.current = { key: base, p: api.suggest(base) };
    return (await fixCache.current.p).find((x) => x.check_id === id);
  }, [cur, pick, res]);
  const applyFix = useCallback(async (o: SuggestionOption) => {
    const base = (cur ?? pick?.input ?? res.input) as DesignInput | undefined;
    if (!base) return;
    const values = { ...base.values };
    for (const [k, v] of Object.entries(o.changes))
      values[k] = { ...(values[k] ?? {}), value: v, source: `Fix applied: ${o.text ?? o.label}` } as DesignInput["values"][string];
    await onRecheck({ ...base, values }, true);
  }, [cur, pick, res, onRecheck]);
  const adv = res.advice!;
  const inp = (cur ?? pick?.input ?? res.input) as DesignInput | undefined;
  const rd = run?.readiness;
  const st = STATUS_UI[pick?.status ?? "no"];
  const checks = run?.checks ?? [];
  const view3d = useRef<HTMLDivElement | null>(null);
  const [focus, setFocus] = useState<{ ids: string[]; title: string; n: number } | null>(null);
  const show3d = (c: Check) => {
    if (!geom) return;
    const ids = partsForCheck(c.check_id, geom);
    if (!ids.length) return;
    setFocus((f) => ({ ids, title: c.name, n: (f?.n ?? 0) + 1 }));
    view3d.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const counts = { PASS: checks.filter((c) => c.status === "PASS").length, FAIL: checks.filter((c) => c.status === "FAIL").length, NOT_CHECKED: checks.filter((c) => c.status === "NOT_CHECKED").length };
  const qlines = run?.quantities?.lines ?? [];
  const concrete = (qlines.find((l) => /^RCC total/i.test(l.item)) ?? qlines.find((l) => /^RCC/i.test(l.item)))?.quantity;
  const steel = qlines.find((l) => /^Reinforcement total/i.test(l.item))?.quantity;
  const [tab, setTab] = useState<"checks" | "ground" | "options" | "values" | "other" | "ready" | "advanced" | "cost">("cost");
  const keepTab = useRef(false);
  useEffect(() => {
    if (keepTab.current) { keepTab.current = false; return; }      // a redesign from Values used stays on that tab
    setTab(pick?.guide ? "ground" : "checks");
  }, [pick]);

  return (
    <div className="space-y-6">
      {/* hero */}
      <section className="overflow-hidden rounded-2xl border border-line bg-white shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line bg-gradient-to-r from-[#0f3460] to-[#1d4e89] px-6 py-5 text-white">
          <div>
            <div className="text-xs uppercase tracking-widest text-white/70">{pick?.given ? "Your design as issued" : "Recommended foundation"}</div>
            <h2 className="mt-1 text-2xl font-semibold">{pick?.label ?? "No foundation found"}</h2>
            <p className="mt-1 max-w-3xl text-sm text-white/85">{pick?.given
              ? `${pick.headline} Open "All foundation options" for the app's own design: ${adv.recommendation ?? ""}`
              : adv.recommendation}</p>
          </div>
          <div className="flex flex-col items-end gap-2">
            <span className={`rounded-full px-3 py-1 text-xs font-semibold ${st.cls}`}>{st.t}</span>
            {rd && <button type="button" onClick={() => setTab("ready")}
              className={`rounded-lg px-4 py-2 text-sm font-bold tracking-wide shadow ring-2 ${READY_UI[rd.level]}`}>{rd.level === "ready" ? "✔ " : ""}{rd.badge}{rd.open ? ` · ${rd.open} open` : ""}</button>}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-px bg-line sm:grid-cols-4 lg:grid-cols-6">
          {KEY_DIMS.filter(([k]) => val(inp, k) != null && (inp?.meta.method !== "ringwall" || k !== "footing_b") && !(k.startsWith("raft") && !inp?.meta.method.includes("raft")) && !(k.startsWith("pile") && !inp?.meta.method.includes("piled")) && !(k.startsWith("footing") && inp?.meta.method !== "ringwall_strip" && inp?.meta.method !== "piled_ringwall")).slice(0, 6).map(([k, l, u]) => (
            <div key={k} className="bg-white px-4 py-3"><div className="text-xs text-steel">{l}</div><div className="num mt-0.5 text-lg font-semibold">{k === "fck" ? `M${val(inp, k)}` : fmt(val(inp, k))} <span className="text-xs font-normal text-steel">{k === "fck" ? "" : u}</span></div>{k === "wall_h" && ["ringwall_strip", "ringwall", "piled_ringwall"].includes(inp?.meta.method ?? "") && val(inp, "Df") != null && (inp?.meta.method !== "ringwall_strip" || val(inp, "footing_D") != null) && (() => { const df = val(inp, "Df") as number, hw = val(inp, "wall_h") as number; const b = inp?.meta.method === "ringwall_strip" ? Math.max(df - (val(inp, "footing_D") as number), 0) : Math.min(df, hw); return <div className="text-[11px] text-steel">{fmt((val(inp, "wall_h") as number) - b)} above + {fmt(b)} below ground</div>; })()}</div>
          ))}
          {concrete ? <div className="bg-white px-4 py-3"><div className="text-xs text-steel">RCC concrete</div><div className="num mt-0.5 text-lg font-semibold">{fmt(concrete)} <span className="text-xs font-normal text-steel">m³</span></div></div> : null}
          {steel ? <div className="bg-white px-4 py-3"><div className="text-xs text-steel">Reinforcement</div><div className="num mt-0.5 text-lg font-semibold">{fmt(steel)} <span className="text-xs font-normal text-steel">t</span></div></div> : null}
          {pick?.improvement && <div className="bg-white px-4 py-3"><div className="text-xs text-steel">Ground to reach</div><div className="num mt-0.5 text-lg font-semibold text-review">{fmt(pick.improvement.sbc_net)} <span className="text-xs font-normal">kPa</span></div></div>}
        </div>
        <div className="flex flex-wrap items-center gap-3 px-6 py-4">
          <div className="flex gap-2 text-sm">
            <span className="rounded-full bg-pass-bg px-3 py-1 font-medium text-pass">{counts.PASS} pass</span>
            <span className="rounded-full bg-fail-bg px-3 py-1 font-medium text-fail">{counts.FAIL} fail</span>
            <span className="rounded-full bg-nc-bg px-3 py-1 font-medium text-nc">{counts.NOT_CHECKED} to confirm</span>
            {checks.some((c) => c.explanation?.near_limit) && <span className="rounded-full bg-review-bg px-3 py-1 font-medium text-review">{checks.filter((c) => c.explanation?.near_limit).length} near the limit</span>}
          </div>
          <div className="ml-auto flex flex-wrap gap-2">
            <button type="button" onClick={() => onReport("pdf")} disabled={!!dl} className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white hover:bg-[#163d6c] disabled:opacity-50">{dl === "pdf" ? "Preparing…" : "Download calculation report (PDF)"}</button>
            {inp?.meta.method === "ringwall_strip" && <button type="button" onClick={() => onReport("calc")} disabled={!!dl}
              title="The calculation section by section (A.1 basic data, A.2 seismic, A.3 wind ... A.9 settlement, 9.4 bearing capacity), each line with formula, substitution and value; for an issued design, its issued values beside ours with the reason for each difference"
              className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium hover:bg-paper disabled:opacity-50">{dl === "calc" ? "Preparing…" : "Calculation sheets (PDF)"}</button>}
            <button type="button" onClick={() => onReport("xlsx")} disabled={!!dl} className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium hover:bg-paper disabled:opacity-50">{dl === "xlsx" ? "Preparing…" : "Excel"}</button>
            <button type="button" onClick={() => onReport("dxf")} disabled={!!dl} title="Plan, section with reinforcement, anchor detail and treated zone, real size in mm, for AutoCAD"
              className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium hover:bg-paper disabled:opacity-50">{dl === "dxf" ? "Preparing…" : "AutoCAD drawings (DXF)"}</button>
            {ringwallSheets(inp) && <button type="button" onClick={() => onReport("sheets")} disabled={!!dl} title="Foundation plan, anchor bolt plan and detail, Section 1-1, Detail-A, Section 2-2: the same three sheets as the DXF, A3 PDF"
              className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium hover:bg-paper disabled:opacity-50">{dl === "sheets" ? "Preparing…" : "Drawing sheets (PDF)"}</button>}
            <SaveButton saved={saved} onSave={onSave} onLibrary={onLibrary} tag={inp?.meta.tank_id ?? ""} />
            <button type="button" onClick={onEdit} className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium hover:bg-paper">Change answers</button>
            <button type="button" onClick={onRestart} className="rounded-lg px-4 py-2 text-sm font-medium text-accent hover:bg-paper">New tank</button>
          </div>
        </div>
      </section>

      {inp && ringwallSheets(inp) && <DrawingPanel inp={inp} dwg={dwg} setDwg={setDwg} onRecheck={onRecheck} />}


      {inp && <AskAssistant inp={inp} run={run} fields={schema.fields} onApply={(next) => onRecheck(next, true)} />}

      {/* 3D */}
      {geom ? <div ref={view3d} className="scroll-mt-4"><Cutaway3D g={geom} checks={checks} focus={focus} /></div> : <div className="grid h-[620px] place-items-center rounded-xl border border-line bg-white text-sm text-steel">Building the 3D model…</div>}

      {/* tabs */}
      <section className="rounded-2xl border border-line bg-white shadow-sm">
        <nav className="flex flex-wrap gap-1 border-b border-line px-3 pt-3">
          {([["cost", "Lowest cost options"], ...(pick?.guide ? [["ground", "Ground improvement: what to do"]] : []), ["ready", "Readiness"], ["advanced", "Advanced: change measurements"], ["checks", `Design checks (${checks.length})`], ["other", "Site screening & other checks"], ["options", "All foundation options"], ["values", "Values used"]] as [typeof tab, string][]).map(([k, t]) => (
            <button key={k} type="button" onClick={() => setTab(k)}
              className={`rounded-t-lg px-4 py-2 text-sm font-medium ${tab === k ? "border border-b-white border-line bg-white text-accent -mb-px" : "text-steel hover:text-ink"}`}>{t}</button>
          ))}
        </nav>
        <div className="p-6">
          {tab === "ground" && pick?.guide && inp && <GroundGuide base={pick.guide} inp={inp} improvement={pick.improvement} />}
          {tab === "cost" && inp && <CostTab adv={adv} pick={pick} inp={inp} schema={schema} onPick={onPick} onRecheck={onRecheck}
            onReserve={(pct) => { keepTab.current = true; return onRedesignValues(ov, pct); }} />}
          {tab === "ready" && rd && inp && <Readiness rd={rd} inp={inp} onRecheck={onRecheck} />}
          {tab === "advanced" && inp && <Advanced inp={inp} schema={schema} onRecheck={onRecheck} checks={checks} />}
          {tab === "checks" && (
            <div className="space-y-5">
              <p className="text-sm text-steel">Each card shows what is checked and the result. Open a card to see the formula, the numbers put into it,
                the code clause and, for a failing check, why it fails and how to fix it. Bars show how much of the limit is used.</p>
              {GROUPS.map(([title, pre]) => {
                const cs = checks.filter((c) => pre.some((p) => c.check_id.startsWith(p)));
                if (!cs.length) return null;
                return (
                  <div key={title}>
                    <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-nc">{title}</h4>
                    <div className="grid gap-2 md:grid-cols-2">{cs.map((c) => <CheckCard key={`${c.check_id}-${c.status}-${c.utilisation}`} c={c} onShow={geom && partsForCheck(c.check_id, geom).length ? () => show3d(c) : undefined}
                      getFix={inp ? getFix : undefined} onApplyFix={inp ? applyFix : undefined} />)}</div>
                  </div>
                );
              })}
            </div>
          )}
          {tab === "other" && (
            <div className="space-y-6">
              <div>
                <h3 className="font-semibold">Site screening</h3>
                <p className="mt-1 text-sm text-steel">Hazards that need their own study. “Needed” items are also listed in the checks as “to confirm”.</p>
                <div className="mt-3 space-y-2">
                  {(run?.screening ?? []).map((x) => (
                    <div key={x.id} className={`rounded-lg border px-4 py-3 ${x.needed ? "border-review/40 bg-review-bg" : "border-line"}`}>
                      <div className="flex items-center justify-between"><span className="font-medium">{x.item}</span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${x.needed ? "bg-review text-white" : "bg-pass-bg text-pass"}`}>{x.needed ? "STUDY NEEDED" : "NOT NEEDED"}</span></div>
                      <p className="mt-1 text-sm text-steel">{x.reason}</p>
                    </div>
                  ))}
                </div>
              </div>
              <div>
                <h3 className="font-semibold">Not calculated by this app, and who covers it</h3>
                <p className="mt-1 text-sm text-steel">A complete tank foundation package also needs these. They are listed so nothing is forgotten.</p>
                <table className="mt-3 w-full text-sm">
                  <thead><tr className="text-left text-xs text-steel"><th className="pb-2">Item</th><th className="pb-2">Reference</th><th className="pb-2">By</th><th className="pb-2">Note</th></tr></thead>
                  <tbody>{(run?.scope ?? []).map((x) => (
                    <tr key={x.item} className="border-t border-line align-top"><td className="py-2 pr-3 font-medium">{x.item}</td><td className="py-2 pr-3 text-steel">{x.ref}</td>
                      <td className="py-2 pr-3"><span className="rounded bg-paper px-2 py-0.5 text-xs">{x.by}</span></td><td className="py-2 text-xs text-steel">{x.note}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            </div>
          )}
          {tab === "options" && (
            <div className="space-y-2">
              {adv.options.map((o) => (
                <div key={o.method} className={`flex flex-wrap items-center gap-3 rounded-lg border px-4 py-3 ${o.method === pick?.method ? "border-accent bg-accent/5" : "border-line"}`}>
                  <span className={`h-2.5 w-2.5 rounded-full ${STATUS_UI[o.status].dot}`} />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium">{o.label} <span className={`ml-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${STATUS_UI[o.status].cls}`}>{STATUS_UI[o.status].t}</span></div>
                    <div className="truncate text-xs text-steel">{o.improvement ? `Ground to ${fmt(o.improvement.sbc_net)} kPa` : o.reasons[0] ?? o.headline}</div>
                  </div>
                  {o.cost != null && <span className="num text-sm">{fmt(o.cost)} {o.objective === "cost" ? "INR" : "m³"}</span>}
                  {o.input && o.method !== pick?.method && <button type="button" onClick={() => onPick(o)} className="rounded-lg border border-line px-3 py-1.5 text-xs font-medium hover:bg-paper">View this one</button>}
                </div>
              ))}
            </div>
          )}
          {tab === "values" && <ValuesTab res={res} inp={inp} schema={schema} ov={ov} onRecheck={onRecheckValues} onRedesign={(o) => { keepTab.current = true; return onRedesignValues(o); }} />}
        </div>
      </section>
    </div>
  );
}


/** Ringwall foundations get the three-sheet EPC drawing set. */
function ringwallSheets(inp?: DesignInput | null): boolean {
  const m = inp?.meta.method ?? "";
  return m === "ringwall_strip" || m === "ringwall" || m === "piled_ringwall";
}

/** The design input with the drawing-sheet details: title block text on meta, treated-zone size as values. */
function withDrawing(inp: DesignInput, d: DrawingDetails): DesignInput {
  const { project_name, tank_id, revision, improve_beyond, improve_depth, ...drawing } = d;
  const values = { ...inp.values };
  const improved = String(inp.values.sbc_basis?.value ?? "") === "improved";
  for (const [k, v] of [["improve_beyond", improve_beyond], ["improve_depth", improve_depth]] as const) {
    if (improved && v !== undefined && v !== "" && Number.isFinite(Number(v)))
      values[k] = { value: Number(v), source: "Drawing details (your input)" } as DesignInput["values"][string];
  }
  return {
    ...inp, values,
    meta: { ...inp.meta, drawing, project_name: project_name || inp.meta.project_name, tank_id: tank_id || inp.meta.tank_id,
            revision: revision || inp.meta.revision },
  };
}

const DWG_FIELDS: [keyof DrawingDetails, string, string][] = [
  ["project_name", "Project", "e.g. Storage terminal, phase 2"], ["tank_id", "Tank ID", "e.g. 112-TT-CR-019C&D"],
  ["client", "Client", ""], ["consultant", "Client's consultant / PMC", ""], ["contractor", "Contractor", ""],
  ["doc_no", "Drawing number", "e.g. ABC-123-STR-DTL-001"], ["revision", "Revision", "00"],
  ["rev_desc", "Revision description", "ISSUED FOR REVIEW"], ["date", "Date", "21.12.26"], ["dept", "Department", "STR"],
  ["drawn", "Drawn by", ""], ["checked", "Checked by", ""], ["approved", "Approved by", ""],
];
const DWG_NUM: [keyof DrawingDetails, string, string][] = [
  ["fgl_el", "FGL elevation (m)", "e.g. 99.700"], ["hpp_el", "HPP elevation (m)", "e.g. 99.900"],
  ["slope", "Tank pad slope", "e.g. 1:100"], ["leak_pipes_deg", "Leak detection pipes every (°)", "e.g. 45"],
  ["ring_drain_w", "Ring drain width (m)", "e.g. 0.6"], ["n_tanks", "Number of identical tanks (BOQ)", "e.g. 2"],
];

function DrawingPanel({ inp, dwg, setDwg, onRecheck }: {
  inp: DesignInput; dwg: DrawingDetails; setDwg: (d: DrawingDetails) => void;
  onRecheck: (inp: DesignInput, geometryToo?: boolean) => Promise<void>;
}) {
  const [d, setD] = useState<DrawingDetails>(dwg);
  const [saved, setSaved] = useState(false);
  const improved = String(inp.values.sbc_basis?.value ?? "") === "improved";
  const coordsTxt = (d.coordinates ?? []).map((c) => `${c.tank}, ${c.N}, ${c.E}`).join("\n");
  const set = (k: keyof DrawingDetails, v: unknown) => { setSaved(false); setD({ ...d, [k]: v }); };
  const apply = async () => {
    setDwg(d);
    setSaved(true);
    if (improved && (d.improve_beyond !== undefined || d.improve_depth !== undefined)) await onRecheck(withDrawing(inp, d), true);
  };
  const box = "w-full rounded-md border border-line bg-white px-2 py-1.5 text-sm";
  return (
    <details className="rounded-2xl border border-line bg-white shadow-sm">
      <summary className="cursor-pointer px-6 py-4 text-sm font-semibold">
        Drawing sheet details <span className="font-normal text-steel">: title block, elevations, slope, coordinates, your notes (printed on the drawings as you type them)</span>
      </summary>
      <div className="space-y-5 border-t border-line px-6 py-5">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {DWG_FIELDS.map(([k, l, ph]) => (
            <label key={k} className="text-xs text-steel">{l}
              <input className={box} value={String(d[k] ?? "")} placeholder={ph} onChange={(e) => set(k, e.target.value)} /></label>
          ))}
        </div>
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {DWG_NUM.map(([k, l, ph]) => (
            <label key={k} className="text-xs text-steel">{l}
              <input className={box} value={String(d[k] ?? "")} placeholder={ph} onChange={(e) => set(k, e.target.value)} /></label>
          ))}
        </div>
        {improved && (
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-xs text-steel">Improved ground: extent beyond the footing edge (m; empty = 1.0)
              <input className={box} value={String(d.improve_beyond ?? "")} placeholder="e.g. 2.0" onChange={(e) => set("improve_beyond", e.target.value)} /></label>
            <label className="text-xs text-steel">Improved ground: depth below founding level (m; empty = to the bottom of the weak layer)
              <input className={box} value={String(d.improve_depth ?? "")} placeholder="e.g. 3.5" onChange={(e) => set("improve_depth", e.target.value)} /></label>
          </div>
        )}
        <div className="grid gap-3 lg:grid-cols-3">
          <label className="text-xs text-steel">Tank coordinates: one per line, "tank, N, E"
            <textarea className={`${box} h-24 font-mono`} defaultValue={coordsTxt} placeholder={"T-101, 1250.000, 3400.000"}
              onChange={(e) => set("coordinates", e.target.value.split("\n").map((l) => l.split(",").map((x) => x.trim()))
                .filter((p) => p[0]).map(([tank, N, E]) => ({ tank, N: N ?? "", E: E ?? "" })))} /></label>
          <label className="text-xs text-steel">Reference drawings: one per line
            <textarea className={`${box} h-24`} defaultValue={(d.reference_drawings ?? []).join("\n")}
              onChange={(e) => set("reference_drawings", e.target.value.split("\n").filter((x) => x.trim()))} /></label>
          <label className="text-xs text-steel">Your notes (added after the notes made from the design): one per line
            <textarea className={`${box} h-24`} defaultValue={(d.notes ?? []).join("\n")}
              onChange={(e) => set("notes", e.target.value.split("\n").filter((x) => x.trim()))} /></label>
        </div>
        <div className="flex items-center gap-3">
          <button type="button" onClick={apply} className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white hover:bg-[#163d6c]">Use these on the drawings</button>
          {saved && <span className="text-sm text-pass">Saved. The PDF report, drawing sheets and DXF now carry them.</span>}
        </div>
      </div>
    </details>
  );
}


function SaveButton({ saved, onSave, onLibrary, tag }: {
  saved: Design | null; tag: string; onLibrary: () => void;
  onSave: (f: { tank_tag: string; note: string; project_id: string; new_project: string; asNew: boolean; reports: boolean }, progress: (t: string) => void) => Promise<string>;
}) {
  const [open, setOpen] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]);
  const [f, setF] = useState({ tank_tag: saved?.tank_tag ?? tag, note: saved?.note ?? "", project_id: saved?.project_id ?? "", new_project: "", reports: true });
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  useEffect(() => {
    if (!open) return;
    setF((x) => ({ ...x, tank_tag: saved?.tank_tag ?? (x.tank_tag || tag), note: saved?.note ?? x.note, project_id: saved?.project_id ?? x.project_id }));
    listAll().then((d) => setProjects(d.projects)).catch(() => setProjects([]));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = async (asNew: boolean) => {
    setMsg(null);
    try { const t = await onSave({ ...f, asNew }, setBusy); setMsg({ ok: true, t }); }
    catch (e) { setMsg({ ok: false, t: (e as Error).message }); }
    finally { setBusy(null); }
  };
  return (
    <>
      <button type="button" onClick={() => { setOpen(true); setMsg(null); }}
        className="rounded-lg border border-pass/40 bg-pass-bg px-4 py-2 text-sm font-semibold text-pass hover:brightness-95">
        {saved ? "✔ Saved · save changes" : "💾 Save design"}</button>
      {open && (
        <div className="fixed inset-0 z-40 grid place-items-center bg-ink/30 p-4" onClick={() => !busy && setOpen(false)}>
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-lg font-semibold">{saved ? "Save changes" : "Save this design"}</h3>
            <p className="mt-1 text-xs text-steel">It opens straight to this result page from <b>My designs</b>.</p>
            <div className="mt-4 space-y-3 text-sm">
              <label className="block"><span className="text-xs text-steel">Tank tag</span>
                <input value={f.tank_tag} onChange={(e) => setF({ ...f, tank_tag: e.target.value })} placeholder="e.g. TK-101"
                  className="mt-1 w-full rounded-lg border border-line px-3 py-2" /></label>
              <label className="block"><span className="text-xs text-steel">Project folder</span>
                <select value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value, new_project: "" })}
                  className="mt-1 w-full rounded-lg border border-line px-3 py-2">
                  <option value="">Unfiled</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select></label>
              <label className="block"><span className="text-xs text-steel">…or a new project</span>
                <input value={f.new_project} onChange={(e) => setF({ ...f, new_project: e.target.value })} placeholder="New project name"
                  className="mt-1 w-full rounded-lg border border-line px-3 py-2" /></label>
              <label className="block"><span className="text-xs text-steel">Note</span>
                <input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder="optional"
                  className="mt-1 w-full rounded-lg border border-line px-3 py-2" /></label>
              <label className="flex items-start gap-2"><input type="checkbox" checked={f.reports} onChange={(e) => setF({ ...f, reports: e.target.checked })} className="mt-1" />
                <span>Also save the reports as documents: calculation report, Excel, AutoCAD drawings{" "}
                  and, for a ringwall with footing, the calculation and drawing sheets</span></label>
            </div>
            {busy && <p className="mt-3 text-sm text-steel">{busy}</p>}
            {msg && <p className={`mt-3 rounded-lg px-3 py-2 text-sm ${msg.ok ? "bg-pass-bg text-pass" : "bg-fail-bg text-fail"}`}>{msg.t}</p>}
            <div className="mt-5 flex flex-wrap justify-end gap-2">
              {msg?.ok && <button type="button" onClick={() => { setOpen(false); onLibrary(); }} className="rounded-lg px-3 py-2 text-sm text-accent hover:bg-paper">Open My designs</button>}
              <button type="button" onClick={() => setOpen(false)} disabled={!!busy} className="rounded-lg px-3 py-2 text-sm text-steel hover:bg-paper">Close</button>
              {saved && <button type="button" onClick={() => go(true)} disabled={!!busy} className="rounded-lg border border-line px-4 py-2 text-sm font-medium hover:bg-paper disabled:opacity-50">Save as new</button>}
              <button type="button" onClick={() => go(false)} disabled={!!busy}
                className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white hover:bg-[#163d6c] disabled:opacity-50">{saved ? "Save changes" : "Save"}</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
