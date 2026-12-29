"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import type { AdvisorItem, AdvisorOption, AdvisorResult, DesignInput, Schema } from "@/lib/types";
import { Button, Card, fmt } from "./ui";

const ANSWER = "Advisor answer";

const STATUS: Record<AdvisorOption["status"], { label: string; cls: string }> = {
  safe: { label: "SAFE", cls: "bg-pass-bg text-pass" },
  tank: { label: "FOUNDATION SAFE", cls: "bg-review-bg text-review" },
  improve: { label: "SAFE WITH GROUND IMPROVEMENT", cls: "bg-review-bg text-review" },
  ground: { label: "GROUND FAILS", cls: "bg-fail-bg text-fail" },
  inputs: { label: "NEEDS INPUT", cls: "bg-nc-bg text-nc" },
  no: { label: "NOT SAFE", cls: "bg-fail-bg text-fail" },
};

function neededLabel(n: AdvisorItem["needed_for"], methods: Schema["methods"]): string {
  if (n === "all") return "needed";
  if (n === "optional") return "optional";
  const names = (n as string[]).map((k) => methods.find((m) => m.key === k)?.label.replace(/\s*\(.*\)$/, "") ?? k);
  return "for " + names.join(", ").toLowerCase();
}

/** Asks the key questions, compares every foundation method and recommends the safe one, with all fixes. */
export function AdvisorPanel({ schema, input, setInput, onUse, labelOf }: {
  schema: Schema; input: DesignInput; setInput: (f: (d: DesignInput) => DesignInput) => void;
  onUse: (inp: DesignInput) => void; labelOf: (k: string) => string;
}) {
  const groups = schema.advisor;
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);
  const [top, setTop] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<AdvisorResult | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const val = (k: string) => (k === "top_above_fgl" ? top : input.values[k]?.value ?? "");
  const setVal = (k: string, v: string) => {
    if (k === "top_above_fgl") { setTop(v); return; }
    setInput((d) => ({ ...d, values: { ...d.values, [k]: { value: v === "" ? null : v, verified: false, source: d.values[k]?.source && d.values[k]?.value !== null ? d.values[k].source : ANSWER } } }));
  };
  const empty = (it: AdvisorItem) => it.key !== "top_above_fgl" && (val(it.key) === "" || val(it.key) === null);
  const neededEmpty = groups.flatMap((g) => g.items).filter((it) => it.needed_for === "all" && empty(it));

  const compare = async () => {
    setBusy(true); setErr(null); setRes(null);
    try { setRes(await api.advise(input, top === "" ? null : Number(top))); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  if (!open) {
    return (
      <Card title="Safe option advisor" right={<Button onClick={() => setOpen(true)}>Start</Button>}>
        <p className="text-sm text-steel">
          Answer a short set of questions about the tank, site and soil. The advisor then tries every foundation method, sizes each one,
          runs every check, and tells you which options are safe, which is cheapest, and for the others every fix with the value to use.
        </p>
      </Card>
    );
  }
  const g = groups[step];
  return (
    <Card title="Safe option advisor" right={<span className="text-xs text-steel">Step {step + 1} of {groups.length + 1}</span>}>
      <div className="mb-3 flex flex-wrap gap-1.5">
        {groups.map((x, i) => (
          <button key={x.key} type="button" onClick={() => setStep(i)}
            className={`rounded px-2 py-1 text-xs ${i === step ? "bg-accent text-white" : "bg-nc-bg text-steel hover:text-ink"}`}>
            {i + 1}. {x.title}{x.items.some((it) => it.needed_for === "all" && empty(it)) ? " •" : ""}
          </button>
        ))}
        <button type="button" onClick={() => setStep(groups.length)}
          className={`rounded px-2 py-1 text-xs ${step === groups.length ? "bg-accent text-white" : "bg-nc-bg text-steel hover:text-ink"}`}>
          {groups.length + 1}. Compare options
        </button>
      </div>

      {g ? (
        <>
          <p className="mb-2 text-sm text-steel">{g.intro} Values already in the project are filled in; answer the empty ones.</p>
          <table className="w-full text-sm">
            <tbody>
              {g.items.map((it) => (
                <tr key={it.key} className="border-t border-line align-middle">
                  <td className="py-1.5 pr-3">{it.question}</td>
                  <td className="py-1.5 pr-3">
                    {it.kind === "choice" ? (
                      <select value={String(val(it.key) ?? "")} onChange={(e) => setVal(it.key, e.target.value)}
                        className="w-40 rounded border border-line bg-white px-2 py-1 text-sm">
                        <option value="">—</option>
                        {it.choices.map((c) => <option key={c}>{c}</option>)}
                      </select>
                    ) : (
                      <input value={String(val(it.key) ?? "")} inputMode="decimal" onChange={(e) => setVal(it.key, e.target.value)}
                        placeholder={it.key === "top_above_fgl" ? "from current inputs" : ""}
                        className={`num w-40 rounded border px-2 py-1 text-right text-sm ${empty(it) && it.needed_for === "all" ? "border-dashed border-fail bg-fail-bg" : empty(it) ? "border-dashed border-nc bg-nc-bg" : "border-line"}`} />
                    )}
                  </td>
                  <td className="py-1.5 pr-3 text-xs text-steel">{it.unit}</td>
                  <td className="py-1.5 text-right text-[11px] text-nc">{neededLabel(it.needed_for, schema.methods)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 flex justify-between">
            <Button kind="ghost" onClick={() => (step === 0 ? setOpen(false) : setStep(step - 1))}>{step === 0 ? "Close" : "← Back"}</Button>
            <Button onClick={() => setStep(step + 1)}>Next →</Button>
          </div>
        </>
      ) : (
        <>
          {neededEmpty.length > 0 && (
            <p className="mb-3 rounded border border-fail/40 bg-fail-bg px-3 py-2 text-sm text-fail">
              Still empty: {neededEmpty.map((it) => it.question).join("; ")}.
            </p>
          )}
          <div className="flex items-center gap-3">
            <Button onClick={compare} disabled={busy}>{busy ? "Comparing all methods… (up to a minute)" : "Compare all foundation methods"}</Button>
            <Button kind="ghost" onClick={() => setStep(step - 1)}>← Back</Button>
          </div>
          {err && <p className="mt-3 text-sm text-fail">{err}</p>}
          {res && <AdvisorResults res={res} onUse={onUse} labelOf={labelOf} />}
        </>
      )}
    </Card>
  );
}

export function AdvisorResults({ res, onUse, labelOf }: { res: AdvisorResult; onUse: (inp: DesignInput) => void; labelOf: (k: string) => string }) {
  if (!res.ready) {
    return <p className="mt-3 text-sm text-fail">{res.message} Missing: {(res.missing ?? []).map(labelOf).join(", ")}.</p>;
  }
  const unit = res.options.find((o) => o.objective)?.objective === "cost" ? "INR" : "m³ concrete";
  return (
    <div className="mt-4 space-y-3">
      <p className={`rounded-md border px-4 py-3 text-sm ${res.options.some((o) => o.status === "safe") ? "border-pass bg-pass-bg" : res.options.some((o) => o.status === "tank" || o.status === "improve") ? "border-review bg-review-bg" : "border-fail bg-fail-bg"}`}>
        <b>{res.recommendation}</b> <span className="text-steel">{res.note} ({res.seconds} s)</span>
      </p>
      {res.options.map((o) => (
        <div key={o.method} className="rounded-md border border-line bg-white p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded px-2 py-0.5 text-[11px] font-semibold tracking-wider ${STATUS[o.status].cls}`}>{STATUS[o.status].label}</span>
            <b className="text-sm">{o.label}</b>
            <span className="text-sm text-steel">{o.headline}</span>
            {o.cost != null && <span className="num ml-auto text-sm">{unit === "INR" ? `INR ${fmt(o.cost)}` : `${fmt(o.cost)} ${unit}`}</span>}
            {o.input && <Button kind="secondary" onClick={() => onUse(o.input!)}>Use this design</Button>}
          </div>
          {o.dims && Object.keys(o.dims).length > 0 && (
            <p className="mt-1.5 text-xs text-steel">Sized: {Object.entries(o.dims).map(([k, v]) => `${labelOf(k)} ${fmt(v)}`).join(" · ")}</p>
          )}
          {o.reasons.length > 0 && <ul className="mt-1.5 list-disc pl-5 text-xs text-fail">{o.reasons.filter(Boolean).map((r) => <li key={r}>{r}</li>)}</ul>}
          {(o.conditions ?? []).length > 0 && <ul className={`mt-1.5 list-disc pl-5 text-xs ${o.status === "improve" ? "font-medium text-review" : "text-steel"}`}>{o.conditions!.map((r) => <li key={r}>{r}</li>)}</ul>}
          {(o.fixes ?? []).length > 0 && (
            <details className="mt-2 text-xs" open={o.status !== "inputs"}>
              <summary className="cursor-pointer font-medium">Fixes and suggested values ({o.fixes!.length})</summary>
              <table className="mt-1.5 w-full">
                <thead className="text-left text-[10px] uppercase tracking-wider text-nc">
                  <tr><th className="pb-1 pr-2 font-medium">Check</th><th className="pb-1 font-medium">Fix</th></tr>
                </thead>
                <tbody>
                  {o.fixes!.map((f) => (
                    <tr key={f.check_id} className="border-t border-line align-top">
                      <td className="py-1 pr-2 w-64">{f.name}</td>
                      <td className="py-1">
                        {f.values.map((v) => (
                          <div key={v.variable}>Change <b>{v.label}</b> from {typeof v.from === "string" ? v.from : fmt(v.from)} to <b>{typeof v.to === "string" ? v.to : fmt(v.to)}</b> {v.unit}
                            {v.utilisation_after != null && <span className="text-steel"> (check then at {(v.utilisation_after * 100).toFixed(0)}%)</span>}</div>
                        ))}
                        {f.targets.map((t) => <div key={t} className="text-review">{t}</div>)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          )}
        </div>
      ))}
    </div>
  );
}
