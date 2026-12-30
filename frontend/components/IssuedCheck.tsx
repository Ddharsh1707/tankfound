"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { CalcSheet, DesignInput, ExplainResult } from "@/lib/types";

const KIND = {
  real: { t: "Fails with these inputs", c: "border-fail/40 bg-fail/5", b: "bg-fail text-white" },
  input: { t: "Depends on an input to confirm", c: "border-amber-400/50 bg-amber-50", b: "bg-amber-500 text-white" },
  default: { t: "Depends on a method option", c: "border-sky-400/50 bg-sky-50", b: "bg-sky-600 text-white" },
} as const;

const n = (v: number | null | undefined, u = "") =>
  v === null || v === undefined ? "–" : `${Math.abs(v) >= 1000 ? v.toLocaleString("en-IN", { maximumFractionDigits: 0 }) : +v.toFixed(Math.abs(v) < 10 ? 3 : 2)}${u && u !== "-" ? ` ${u}` : ""}`;

/** The engineer's explanation for one cause: accepted when it gives a value or basis the check uses. */
function ExplainBox({ inp, cause, onApply }: { inp: DesignInput; cause: string; onApply: (next: DesignInput) => Promise<void> }) {
  const [text, setText] = useState("");
  const [res, setRes] = useState<ExplainResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const past = (inp.meta.explanations ?? []).filter((e) => e.cause === cause);
  const check = async () => {
    setBusy(true); setErr(""); setRes(null);
    try { setRes(await api.explainNote(inp, cause, text)); } catch (e) { setErr(String((e as Error)?.message ?? e)); } finally { setBusy(false); }
  };
  const use = async () => { if (res?.input) { setBusy(true); try { await onApply(res.input); setRes(null); setText(""); } finally { setBusy(false); } } };
  const fmt = (v: unknown) => (typeof v === "number" ? +v.toFixed(3) : String(v ?? "–"));
  return (
    <div className="mt-3 rounded-lg border border-line bg-white p-3">
      {past.map((e, i) => (
        <div key={i} className="mb-2 rounded-md bg-pass/10 p-2 text-xs">
          <b>Explanation used ({e.date}):</b> &ldquo;{e.text}&rdquo;
          <div className="text-steel">{e.changes.map((c) => `${c.label}: ${fmt(c.from)} → ${fmt(c.to)} ${c.unit}`).join("; ")}</div>
        </div>))}
      <label className="text-sm font-medium" htmlFor={`ex-${cause}`}>Your explanation</label>
      <textarea id={`ex-${cause}`} value={text} onChange={(e) => setText(e.target.value)} rows={2}
        placeholder="State the basis and the value, e.g. a soil report value, a vendor-confirmed load, a plate load test result, bars provided"
        className="mt-1 w-full rounded-md border border-line p-2 text-sm" />
      <button type="button" onClick={check} disabled={busy || text.trim().length < 5}
        className="mt-2 rounded-lg bg-ink px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">{busy ? "Checking…" : "Check my explanation"}</button>
      {err && <p className="mt-2 text-sm text-fail">{err}</p>}
      {res && (
        <div className={`mt-3 rounded-md p-3 text-sm ${res.accepted ? "border border-pass/40 bg-pass/5" : "border border-fail/40 bg-fail/5"}`}>
          <p><b>{res.accepted ? "Accepted." : "Not accepted."}</b> {res.reply.replace(/^Accepted\. /, "")}</p>
          {res.changes.length > 0 && (
            <ul className="mt-2 list-disc pl-5">{res.changes.map((c) => <li key={c.key}>{c.label}: {fmt(c.from)} → <b>{fmt(c.to)}</b> {c.unit}</li>)}</ul>)}
          {res.notes.map((n, i) => <p key={i} className="mt-1 text-steel">{n}</p>)}
          {res.after && res.after.length > 0 && (
            <ul className="mt-2">{res.after.map((x) => (
              <li key={x.id}><span className={`mr-1 rounded px-1.5 text-xs font-semibold text-white ${x.status === "PASS" ? "bg-pass" : x.status === "FAIL" ? "bg-fail" : "bg-steel"}`}>{x.status}</span>
                {x.name}: {fmt(x.demand)} against {fmt(x.capacity)} {x.unit}</li>))}</ul>)}
          {res.consequence && <p className="mt-2"><b>What will happen if it is built as it is:</b> {res.consequence}</p>}
          {res.accepted && res.input && (
            <button type="button" onClick={use} disabled={busy}
              className="mt-3 rounded-lg bg-pass px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">{busy ? "Re-checking…" : "Use it and re-check the design"}</button>)}
        </div>)}
    </div>
  );
}

/** Why checks fail, with the issued calculation's own lines checked with a calculator (for an issued design). */
export default function IssuedCheck({ inp, onApply }: { inp: DesignInput; onApply: (next: DesignInput) => Promise<void> }) {
  const [r, setR] = useState<CalcSheet | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  useEffect(() => {
    let live = true;
    setR(null); setErr("");
    if (inp.meta.method !== "ringwall_strip") return;
    api.calcsheet(inp).then((x) => live && setR(x)).catch((e) => live && setErr(String(e?.message ?? e)));
    return () => { live = false; };
  }, [inp]);
  if (inp.meta.method !== "ringwall_strip") return null;
  if (err) return null;
  if (!r) return <section className="rounded-2xl border border-line bg-white p-5 text-sm text-steel shadow-sm">Working out why each check passes or fails…</section>;
  const used = inp.meta.explanations ?? [];
  if (!r.why.length && !r.arith.length && !used.length) return null;
  const issued = r.arith.length > 0;
  const tryIt = async (w: CalcSheet["why"][number]) => {
    if (!w.action) return;
    setBusy(w.title);
    const values = { ...inp.values };
    for (const [k, v] of Object.entries(w.action))
      values[k] = { ...(values[k] ?? {}), value: v, verified: false, source: `Tried from "Why checks fail": ${w.action_label}` } as DesignInput["values"][string];
    try { await onApply({ ...inp, values }); } finally { setBusy(""); }
  };
  return (
    <section className="rounded-2xl border border-line bg-white p-5 shadow-sm">
      <h2 className="text-lg font-semibold">{issued ? "Issued calculation check: why the app shows failures" : "Why checks fail"}</h2>
      <p className="mt-1 text-sm text-steel">
        The app runs the same checks as the issued calculation, section by section, with its methods, and corrects only the arithmetic and formula slips (each one is named). Every value comes from your inputs; it does not copy the document&apos;s conclusions.
        {issued && " Below: lines of the issued calculation you can check with a calculator, then each issued value beside the app's with the formula, then the cause of each failing check."}
      </p>

      {used.length > 0 && (
        <div className="mt-4 rounded-xl border border-pass/40 bg-pass-bg p-4 text-sm">
          <b>Engineer&apos;s explanations used in this design ({used.length})</b>
          <ul className="mt-1 list-disc pl-5">{used.map((e, i) => (
            <li key={i}><b>{e.cause}</b> ({e.date}): &ldquo;{e.text}&rdquo; <span className="text-steel">
              {e.changes.map((c) => `${c.label} ${typeof c.from === "number" ? +c.from.toFixed(3) : String(c.from ?? "–")} → ${typeof c.to === "number" ? +c.to.toFixed(3) : String(c.to)} ${c.unit}`).join("; ")}</span></li>))}</ul>
          <p className="mt-1 text-xs text-steel">Printed in the PDF reports. The results shown come from re-checking the design with these inputs.</p>
        </div>)}

      {issued && (
        <>
          <h3 className="mt-5 text-sm font-semibold uppercase tracking-wide text-steel">1. Lines you can check with a calculator</h3>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead><tr className="border-b border-line text-left text-xs text-steel"><th className="py-2 pr-3">Page</th><th className="pr-3">Item</th><th className="pr-3">What it says</th><th className="pr-3">What a calculator gives</th><th>Note</th></tr></thead>
              <tbody>{r.arith.map((x, i) => (
                <tr key={i} className="border-b border-line/60 align-top">
                  <td className="py-2 pr-3 text-steel">{x.page}</td><td className="pr-3 font-medium">{x.item}</td>
                  <td className="pr-3 text-fail">{x.says}</td>
                  <td className="pr-3"><span className="font-mono text-xs">{x.shown}</span> = <b>{x.result ?? n(x.value, x.unit)}</b></td>
                  <td className="text-steel">{x.note}</td>
                </tr>))}</tbody>
            </table>
          </div>

          <h3 className="mt-6 text-sm font-semibold uppercase tracking-wide text-steel">2. Issued value beside the app&apos;s value</h3>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full min-w-[820px] text-sm">
              <thead><tr className="border-b border-line text-left text-xs text-steel"><th className="py-2 pr-3">Item</th><th className="pr-3">Page</th><th className="pr-3">Issued</th><th className="pr-3">App</th><th className="pr-3">Formula and substitution</th><th>Why they differ</th></tr></thead>
              <tbody>{r.comparison.map((x) => (
                <tr key={x.key} className="border-b border-line/60 align-top">
                  <td className="py-2 pr-3 font-medium">{x.item}</td><td className="pr-3 text-steel">{x.page}</td>
                  <td className={`pr-3 ${x.same ? "" : "text-fail"}`}>{n(x.issued, x.unit)}</td>
                  <td className="pr-3 font-semibold">{n(x.ours, x.unit)}</td>
                  <td className="pr-3"><span className="font-mono text-xs">{x.formula}</span>{x.sub && <div className="font-mono text-xs text-steel">{x.sub}</div>}{x.ref && <div className="text-xs text-steel">{x.ref}</div>}</td>
                  <td className={x.same ? "text-pass" : "text-steel"}>{x.same ? "same (within 3%)" : x.why}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </>
      )}

      {r.why.length > 0 && (
        <>
          <h3 className="mt-6 text-sm font-semibold uppercase tracking-wide text-steel">{issued ? "3. " : ""}Why each failing check fails ({r.counts.FAIL} checks, {r.why.length} causes)</h3>
          <div className="mt-2 grid gap-3">
            {r.why.map((w) => (
              <div key={w.title} className={`rounded-xl border p-4 ${KIND[w.kind].c}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${KIND[w.kind].b}`}>{KIND[w.kind].t}</span>
                  <span className="font-semibold">{w.title}</span>
                </div>
                <ul className="mt-2 text-sm">{w.checks.map((c) => (
                  <li key={c.id}><span className="font-mono text-xs text-steel">{c.id}</span> {c.name}: <b>{n(c.demand, c.unit)}</b> against {n(c.capacity, c.unit)}</li>))}</ul>
                <p className="mt-2 text-sm">{w.text}</p>
                {w.issued && <p className="mt-2 text-sm text-steel"><b>Issued calculation:</b> {w.issued}</p>}
                <ExplainBox inp={inp} cause={w.title} onApply={onApply} />
                {w.action && (
                  <button type="button" disabled={!!busy} onClick={() => tryIt(w)}
                    className="mt-3 rounded-lg border border-line bg-white px-3 py-1.5 text-sm font-medium hover:bg-paper disabled:opacity-50">
                    {busy === w.title ? "Re-checking…" : w.action_label}</button>)}
              </div>))}
          </div>
          <p className="mt-3 text-xs text-steel">Red: fails under the code method with the inputs given. Amber: turns on an input (soil, water table, vendor load) that the soil report or vendor should confirm. Blue: turns on a method option the engineer may choose. Trying an option re-checks the whole design; your other inputs stay as they are.</p>
        </>
      )}
    </section>
  );
}
