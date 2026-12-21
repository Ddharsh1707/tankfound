"use client";
import { useState } from "react";
import type { AutoResult, Check, RunResult, Status, Suggestion, SuggestionOption } from "@/lib/types";
import { Button, Card, StatusChip, STATUS_HELP, fmt } from "./ui";

type Filter = "ALL" | Status;

export function ResultsStep({ result, suggestions, auto, busy, onApply, onAuto, onApplyAuto, labelOf }: {
  result: RunResult; suggestions: Record<string, Suggestion>; auto: AutoResult | null; busy: boolean;
  onApply: (o: SuggestionOption) => void; onAuto: () => void; onApplyAuto: () => void; labelOf: (k: string) => string;
}) {
  const [filter, setFilter] = useState<Filter>("ALL");
  const c = result.summary.counts;
  const checks = result.checks.filter((x) => filter === "ALL" || x.status === filter);
  const order: Status[] = ["FAIL", "REVIEW", "NOT_CHECKED", "PASS"];

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {order.map((s) => (
          <button key={s} type="button" onClick={() => setFilter(filter === s ? "ALL" : s)} title={STATUS_HELP[s]}
            className={`rounded-md border bg-white p-3 text-left transition ${filter === s ? "border-accent ring-1 ring-accent" : "border-line hover:border-steel"}`}>
            <StatusChip status={s} />
            <div className="num mt-2 text-3xl font-semibold">{c[s] ?? 0}</div>
            <div className="text-xs text-steel">{STATUS_HELP[s]}</div>
          </button>
        ))}
      </div>

      <div className={`rounded-md border px-4 py-3 text-sm ${result.summary.engineering_feasible ? "border-pass bg-pass-bg" : (c.FAIL ?? 0) > 0 ? "border-fail bg-fail-bg" : "border-review bg-review-bg"}`}>
        <b>{result.summary.engineering_feasible ? "All checks pass with verified inputs and clauses." :
          (c.FAIL ?? 0) > 0 ? `Design not acceptable: ${c.FAIL} check${c.FAIL === 1 ? "" : "s"} fail.` :
            "No numerical failures, but the design is not yet verified."}</b>{" "}
        {result.summary.not_implemented ? `${result.summary.not_implemented} further checks are not built yet and are listed as not checked. ` : ""}
        <span className="text-steel">{result.summary.note}</span>
      </div>

      {result.warnings.length > 0 && (
        <Card title="Data consistency warnings">
          <ul className="list-disc space-y-1 pl-5 text-sm text-review">{result.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </Card>
      )}

      {(c.FAIL ?? 0) > 0 && (
        <Card title="Find a passing design" right={<Button onClick={onAuto} disabled={busy}>{busy ? "Working…" : "Run design search"}</Button>}>
          <p className="text-sm text-steel">
            Changes only the approved design variables of the selected method (footing, ringwall or raft dimensions, number or spacing of piles, bar sizes and spacing, hoop bars, stirrups, number of anchors),
            reruns every check after each change, and stops when nothing more can be fixed. Soil data, vendor loads and limits are never changed.
          </p>
          {auto && <AutoPanel auto={auto} onApply={onApplyAuto} labelOf={labelOf} />}
        </Card>
      )}

      <Card title={`Checks${filter !== "ALL" ? ` (${filter.replace("_", " ").toLowerCase()})` : ""}`}
        right={filter !== "ALL" ? <Button kind="ghost" onClick={() => setFilter("ALL")}>Show all</Button> : undefined}>
        <div className="divide-y divide-line">
          {checks.map((ch) => <CheckRow key={ch.check_id} check={ch} suggestion={suggestions[ch.check_id]} onApply={onApply} labelOf={labelOf} />)}
        </div>
      </Card>

      {result.quantities && (
        <Card title="Quantities (ringwall with strip footing)">
          {result.quantities.lines.length > 0 ? (
            <table className="w-full max-w-3xl text-sm">
              <thead className="text-left text-[11px] uppercase tracking-wider text-nc"><tr>
                <th className="pb-2 pr-3 font-medium">Item</th><th className="pb-2 pr-3 text-right font-medium">Quantity</th>
                <th className="pb-2 font-medium">Basis</th></tr></thead>
              <tbody>
                {result.quantities.lines.map((l) => (
                  <tr key={l.item} className={`border-t border-line ${l.item.endsWith("total") ? "font-semibold" : ""}`}>
                    <td className="py-1.5 pr-3">{l.item}</td>
                    <td className="num py-1.5 pr-3 text-right whitespace-nowrap">{l.quantity.toFixed(l.unit === "t" ? 2 : 1)} {l.unit}</td>
                    <td className="num py-1.5 text-xs text-steel">{l.basis}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="text-sm text-steel"><b className="text-ink">Not calculated. Needed: </b>{result.quantities.missing.map(labelOf).join("; ")}</p>
          )}
          <p className="mt-2 text-xs text-nc">Ring volumes use each component&apos;s own centroid diameter. Steel at 7850 kg/m³; lap allowance on circumferential bars only.</p>
        </Card>
      )}

      {result.derived.length > 0 && (
        <Card title="Calculated tank quantities">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-[11px] uppercase tracking-wider text-nc"><tr>
                <th className="pb-2 pr-3 font-medium">Quantity</th><th className="pb-2 pr-3 font-medium">Value</th>
                <th className="pb-2 pr-3 font-medium">Formula</th><th className="pb-2 font-medium">Clause</th></tr></thead>
              <tbody>
                {result.derived.map((d, i) => (
                  <tr key={i} className="border-t border-line align-top">
                    <td className="py-1.5 pr-3"><span className="num font-semibold">{d.symbol}</span> <span className="text-steel">{d.name}</span>
                      {d.note && <div className="text-xs text-review">{d.note}</div>}</td>
                    <td className="num py-1.5 pr-3 whitespace-nowrap">{fmt(d.value, d.unit)}</td>
                    <td className="num py-1.5 pr-3 text-xs text-steel">{d.formula}</td>
                    <td className="py-1.5 text-xs">{d.clause ? <ClauseTag c={d.clause} /> : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}

function ClauseTag({ c }: { c: NonNullable<Check["clause"]> }) {
  return (
    <span className={`whitespace-nowrap rounded px-1.5 py-0.5 ${c.verified ? "bg-pass-bg text-pass" : "bg-review-bg text-review"}`}>
      {c.standard} {c.reference}{c.verified ? "" : " · unverified"}
    </span>
  );
}

function UtilBar({ u, status }: { u: number | null; status: Status }) {
  if (u === null) return <div className="h-1.5 w-28 rounded bg-nc-bg" />;
  const w = Math.min(u, 1.5) / 1.5 * 100;
  const col = status === "FAIL" ? "bg-fail" : status === "REVIEW" ? "bg-review" : "bg-pass";
  return (
    <div className="relative h-1.5 w-28 rounded bg-nc-bg" title={`utilisation ${(u * 100).toFixed(0)}%`}>
      <div className={`h-1.5 rounded ${col}`} style={{ width: `${w}%` }} />
      <div className="absolute top-[-3px] h-3 w-px bg-ink" style={{ left: `${100 / 1.5}%` }} />
    </div>
  );
}

function CheckRow({ check, suggestion, onApply, labelOf }: {
  check: Check; suggestion?: Suggestion; onApply: (o: SuggestionOption) => void; labelOf: (k: string) => string;
}) {
  const [open, setOpen] = useState(check.status === "FAIL");
  const e = check.explanation;
  return (
    <div className="py-3">
      <button type="button" onClick={() => setOpen(!open)} className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 text-left">
        <StatusChip status={check.status} />
        <span className="min-w-[16rem] flex-1 text-sm font-semibold">{check.name}</span>
        <span className="text-xs text-nc">{check.load_case !== "-" ? check.load_case : ""}</span>
        <span className="num w-56 text-right text-sm">
          {check.demand !== null ? <>{fmt(check.demand)} <span className="text-nc">{check.comparator === ">=" ? "≥" : "≤"}</span> {fmt(check.capacity, check.unit)}</> : <span className="text-nc">–</span>}
        </span>
        <UtilBar u={check.utilisation} status={check.status} />
        <span className="w-4 text-nc">{open ? "▾" : "▸"}</span>
      </button>

      {open && (
        <div className="mt-3 space-y-3 pl-1 md:pl-[7.5rem]">
          <p className="text-sm">{e.headline}</p>
          {e.why && <p className="text-sm text-steel"><b className="text-ink">Why: </b>{e.why}</p>}

          {check.status === "FAIL" && suggestion && <SuggestionBox s={suggestion} onApply={onApply} />}
          {check.status === "FAIL" && check.corrective_actions.length > 0 && (
            <div className="text-sm"><b>Other ways to fix it:</b>
              <ul className="mt-1 list-disc pl-5 text-steel">{check.corrective_actions.map((a) => <li key={a}>{a}</li>)}</ul></div>
          )}
          {check.status === "NOT_CHECKED" && check.missing_inputs.length > 0 && (
            <div className="text-sm text-steel"><b className="text-ink">Needed: </b>{check.missing_inputs.map(labelOf).join("; ")}</div>
          )}
          {check.unverified_inputs.length > 0 && (
            <details className="text-xs text-steel"><summary className="cursor-pointer">Unverified inputs used ({check.unverified_inputs.length})</summary>
              <p className="mt-1">{check.unverified_inputs.map(labelOf).join(" · ")}</p></details>
          )}
          {check.steps.length > 0 && (
            <details className="text-xs">
              <summary className="cursor-pointer text-accent">Calculation steps ({check.steps.length}){check.clause ? <> · <ClauseTag c={check.clause} /></> : null}</summary>
              <table className="mt-2 w-full">
                <tbody>
                  {check.steps.map((s, i) => (
                    <tr key={i} className="border-t border-line align-top">
                      <td className="py-1 pr-2"><span className="num font-semibold">{s.symbol}</span> <span className="text-steel">{s.name}</span></td>
                      <td className="num py-1 pr-2 text-steel">{s.formula}</td>
                      <td className="num py-1 pr-2 text-nc">{s.substitution}</td>
                      <td className="num py-1 whitespace-nowrap text-right font-semibold">{fmt(s.value, s.unit)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          )}
        </div>
      )}
    </div>
  );
}

function SuggestionBox({ s, onApply }: { s: Suggestion; onApply: (o: SuggestionOption) => void }) {
  return (
    <div className="rounded-md border border-accent/40 bg-[#f1f6fb] p-3 text-sm">
      <div className="mb-2 font-semibold text-accent">Suggested values</div>
      {s.options.length > 0 ? (
        <div className="space-y-2">
          {s.options.map((o) => (
            <div key={o.variable} className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <span className="min-w-[12rem]">{o.label}</span>
              <span className="num">{fmt(o.from, o.unit)} → <b>{fmt(o.to, o.unit)}</b></span>
              <span className="text-xs text-steel">this check then at {(o.check_after.utilisation * 100).toFixed(0)}% utilisation;
                {" "}{o.still_failing.length === 0 ? "all other checks pass" : `${o.still_failing.length} other check${o.still_failing.length === 1 ? "" : "s"} still fail`}</span>
              <Button kind="secondary" onClick={() => onApply(o)}>Apply and recheck</Button>
            </div>
          ))}
        </div>
      ) : s.message ? <p className="text-steel">{s.message}</p> : null}
      {s.targets.length > 0 && (
        <div className="mt-2"><b>{s.no_design_variable ? "No footing dimension can fix this. Target for the ground or inputs:" : "Target:"}</b>
          <ul className="mt-1 list-disc pl-5 text-steel">{s.targets.map((t) => <li key={t}>{t}</li>)}</ul></div>
      )}
    </div>
  );
}

function AutoPanel({ auto, onApply, labelOf }: { auto: AutoResult; onApply: () => void; labelOf: (k: string) => string }) {
  const changes = Object.entries(auto.changes);
  return (
    <div className="mt-3 space-y-3 text-sm">
      {changes.length > 0 ? (
        <table className="w-full max-w-xl">
          <thead className="text-left text-[11px] uppercase tracking-wider text-nc"><tr><th className="pb-1 font-medium">Changed value</th><th className="pb-1 font-medium">From</th><th className="pb-1 font-medium">To</th></tr></thead>
          <tbody>{changes.map(([k, v]) => (
            <tr key={k} className="border-t border-line"><td className="py-1">{labelOf(k)}</td><td className="num py-1">{fmt(v.from)}</td><td className="num py-1 font-semibold">{fmt(v.to)}</td></tr>))}
          </tbody>
        </table>
      ) : <p>No design variable change helps.</p>}
      {auto.remaining_failures.length > 0 ? (
        <p className="text-fail"><b>Still failing after the search:</b> {auto.remaining_failures.map((f) => f.name).join("; ")}</p>
      ) : <p className="text-pass"><b>Every check passes numerically</b> (still needs verification and engineer approval).</p>}
      {auto.recommendations.map((r) => <p key={r} className="rounded border border-review/40 bg-review-bg px-3 py-2 text-review">{r}</p>)}
      {changes.length > 0 && <Button onClick={onApply}>Apply these changes and recheck</Button>}
    </div>
  );
}
