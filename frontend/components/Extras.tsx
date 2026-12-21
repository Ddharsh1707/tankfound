"use client";
import { useEffect, useState } from "react";
import { api, revisionsWhere } from "@/lib/api";
import type { DesignInput, ExtractResult, OptimiseResult, RunListItem } from "@/lib/types";
import { Button, Card, fmt } from "./ui";

/* ---------------------------------------------------------------- optimiser */
export function OptimisePanel({ input, labelOf, onApply }: {
  input: DesignInput; labelOf: (k: string) => string; onApply: (inp: DesignInput) => void;
}) {
  const [objective, setObjective] = useState("cost");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<OptimiseResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setErr(null);
    try { setRes(await api.optimise(input, objective)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const unit = res?.objective === "cost" ? "" : res?.objective === "steel" ? "t" : "m³";
  return (
    <Card title="Optimise the design" right={
      <div className="flex items-center gap-2">
        <select value={objective} onChange={(e) => setObjective(e.target.value)} className="rounded border border-line bg-white px-2 py-1 text-sm">
          <option value="cost">Least cost (needs unit rates)</option><option value="concrete">Least concrete</option>
          <option value="steel">Least steel</option><option value="excavation">Least excavation</option>
        </select>
        <Button onClick={run} disabled={busy}>{busy ? "Searching… (10–60 s)" : "Optimise"}</Button>
      </div>}>
      <p className="text-sm text-steel">
        Searches the main dimensions of the selected method inside your limits (step 1): wall and footing sizes, raft thickness and
        projection, or the number / spacing of piles. For each it sizes the bars and anchors at least steel, reruns every check, and ranks
        the designs that pass. Soil data, pile capacities, vendor loads and limits are never changed.
      </p>
      {err && <p className="mt-2 text-sm text-fail">{err}</p>}
      {res && (
        <div className="mt-3 space-y-3 text-sm">
          {res.feasible ? (
            <>
              <p className="text-pass"><b>Passing design found</b> ({res.explored} geometries searched, {res.candidates} passed). Objective
                ({res.objective}): <b className="num">{fmt(res.best_value ?? null, unit)}</b>
                {res.baseline_value ? <> vs current <span className="num">{fmt(res.baseline_value, unit)}</span></> : null}.</p>
              {Object.keys(res.changes ?? {}).length === 0 ? <p className="text-steel">The current design is already the best one found; nothing to change.</p> :
              <table className="w-full max-w-xl">
                <thead className="text-left text-[11px] uppercase tracking-wider text-nc"><tr><th className="pb-1 font-medium">Value</th><th className="pb-1 font-medium">Now</th><th className="pb-1 font-medium">Optimised</th></tr></thead>
                <tbody>{Object.entries(res.changes ?? {}).map(([k, v]) => (
                  <tr key={k} className="border-t border-line"><td className="py-1">{labelOf(k)}</td><td className="num py-1">{fmt(v.from)}</td><td className="num py-1 font-semibold">{fmt(v.to)}</td></tr>))}
                </tbody>
              </table>}
              {res.breakdown && (
                <p className="text-xs text-steel">Cost breakdown: {Object.entries(res.breakdown).map(([k, v]) => `${k} ${fmt(v)}`).join(" · ")}</p>
              )}
              {res.ground_failures.length > 0 && (
                <p className="text-review">Still governed by the ground: {res.ground_failures.map((g) => g.name).join("; ")}.</p>
              )}
              {Object.keys(res.changes ?? {}).length > 0 && <Button onClick={() => res.input && onApply(res.input)}>Apply optimised design and recheck</Button>}
            </>
          ) : (
            <div className="rounded border border-fail/40 bg-fail-bg px-3 py-2 text-fail">
              <b>No passing design within your limits.</b> {res.message}
              {res.ground_failures.length > 0 && <> Governed by the ground: {res.ground_failures.map((g) => g.name).join("; ")}. Improve the ground
                (enter the improved-ground values, with SBC basis = improved) or choose a piled method.</>}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- document import */
export function DocImport({ input, onAccept }: {
  input: DesignInput; onAccept: (items: { key: string; value: number; source: string }[]) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<ExtractResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<Set<string>>(new Set());
  const upload = async (f: File) => {
    setBusy(true); setErr(null); setRes(null); setDone(new Set());
    const current = Object.fromEntries(Object.entries(input.values).map(([k, v]) => [k, v.value]));
    try { setRes(await api.extract(f, current)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const accept = (keys: string[]) => {
    const items = (res?.items ?? []).filter((i) => keys.includes(i.key));
    onAccept(items.map((i) => ({ key: i.key, value: i.value, source: i.source })));
    setDone(new Set([...done, ...keys]));
  };
  return (
    <Card title="Import values from a document (vendor MDS, GA, soil report)">
      <p className="mb-2 text-sm text-steel">
        Claude reads the PDF and proposes values with the page they came from. Nothing is used until you accept it, and accepted values stay
        <b> unverified</b> until you tick Verified against the document. Values that differ from what is already entered are flagged as conflicts.
      </p>
      <input type="file" accept="application/pdf" disabled={busy} onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
        className="text-sm file:mr-3 file:rounded file:border file:border-line file:bg-white file:px-3 file:py-1.5 file:text-sm" />
      {busy && <p className="mt-2 text-sm text-steel">Reading document…</p>}
      {err && <p className="mt-2 text-sm text-fail">{err}</p>}
      {res && (res.items.length === 0 ? <p className="mt-2 text-sm text-steel">{res.message ?? "No matching values found."}</p> : (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-[11px] uppercase tracking-wider text-nc"><tr>
              <th className="pb-1 font-medium">Parameter</th><th className="pb-1 font-medium">Found</th><th className="pb-1 font-medium">Now</th>
              <th className="pb-1 font-medium">Page · quote</th><th /></tr></thead>
            <tbody>{res.items.map((i) => (
              <tr key={i.key} className={`border-t border-line align-top ${i.conflict ? "bg-review-bg" : ""}`}>
                <td className="py-1 pr-2">{i.label}{i.unit !== i.expected_unit && <div className="text-xs text-review">unit in document: {i.unit} (expected {i.expected_unit})</div>}</td>
                <td className="num py-1 pr-2">{fmt(i.value, i.expected_unit)}</td>
                <td className="num py-1 pr-2">{i.current !== undefined ? fmt(i.current) : "–"}{i.conflict && <div className="text-xs font-semibold text-review">CONFLICT</div>}</td>
                <td className="py-1 pr-2 text-xs text-steel">p.{i.page} · “{i.quote}”{i.note && <div>{i.note}</div>}</td>
                <td className="py-1">{done.has(i.key) ? <span className="text-xs text-pass">accepted</span> :
                  <Button kind="secondary" onClick={() => accept([i.key])}>Accept</Button>}</td>
              </tr>))}
            </tbody>
          </table>
          <div className="mt-2"><Button kind="ghost" onClick={() => accept(res.items.filter((i) => !i.conflict).map((i) => i.key))}>Accept all without conflicts</Button></div>
        </div>
      ))}
    </Card>
  );
}

/* ---------------------------------------------------------------- revisions */
export function Revisions({ onLoad, refreshKey }: { onLoad: (inp: DesignInput) => void; refreshKey: number }) {
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [where, setWhere] = useState<string>("");
  useEffect(() => { api.listRuns().then(setRuns).catch((e) => setErr((e as Error).message)); }, [refreshKey]);
  useEffect(() => { revisionsWhere().then(setWhere); }, []);
  return (
    <Card title="Saved revisions">
      <p className="mb-3 text-sm text-steel">Every saved run keeps its exact inputs (with a SHA-256 fingerprint) and its results, so it can be reopened and reproduced.
        {where === "browser" && <> Revisions are kept <b>in this browser only</b>; to pass a design to a colleague, use <b>Save file</b> and send the .json.</>}
        {where === "shared" && <> Revisions are shared with everyone who can open this page.</>}</p>
      {err && <p className="text-sm text-fail">{err}</p>}
      {runs && runs.length === 0 && <p className="text-sm text-steel">Nothing saved yet. Use <b>Save revision</b> at the top.</p>}
      {runs && runs.length > 0 && (
        <table className="w-full text-sm">
          <thead className="text-left text-[11px] uppercase tracking-wider text-nc"><tr>
            <th className="pb-1 font-medium">Saved</th><th className="pb-1 font-medium">Tank · rev</th><th className="pb-1 font-medium">Note</th>
            <th className="pb-1 font-medium">Result</th><th className="pb-1 font-medium">Fingerprint</th><th /></tr></thead>
          <tbody>{runs.map((r) => (
            <tr key={r.id} className="border-t border-line">
              <td className="py-1.5 pr-2 text-xs">{new Date(r.created_at).toLocaleString()}</td>
              <td className="py-1.5 pr-2">{r.tank_id} · {r.revision}</td>
              <td className="py-1.5 pr-2 text-steel">{r.note}</td>
              <td className="num py-1.5 pr-2 text-xs">FAIL {r.summary.counts.FAIL} · REVIEW {r.summary.counts.REVIEW} · PASS {r.summary.counts.PASS}</td>
              <td className="num py-1.5 pr-2 text-xs text-nc">{r.input_snapshot_sha256.slice(0, 12)}…</td>
              <td className="py-1.5"><Button kind="secondary" onClick={async () => onLoad((await api.getRun(r.id)).input_snapshot)}>Open</Button></td>
            </tr>))}
          </tbody>
        </table>
      )}
    </Card>
  );
}
