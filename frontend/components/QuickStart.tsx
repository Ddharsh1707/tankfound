"use client";
import { useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { DesignInput, QuickStartItem, QuickStartResult, Schema } from "@/lib/types";
import { AdvisorResults } from "./Advisor";
import { Button, Card, fmt } from "./ui";

const OTHER = "Other (not listed)";

/** Which questions show, given the answers so far. */
function visible(it: QuickStartItem, a: Record<string, string>): boolean {
  switch (it.key) {
    case "zone": case "vb": return a.city === OTHER;
    case "rho": return a.product === "Other (enter density)";
    case "soil": return a.report !== "Yes";
    case "sbc": case "es": case "site": return a.report === "Yes";
    default: return it.key.startsWith("pile_") ? a.piles === "Yes" : true;
  }
}
const REQUIRED = ["city", "D", "H"];

/** Start fresh: pick the city, answer a few questions, get every other value from code tables and the safe method. */
export function QuickStart({ schema, onUse, labelOf }: {
  schema: Schema; onUse: (inp: DesignInput) => void; labelOf: (k: string) => string;
}) {
  const qs = schema.quickstart;
  const init = useMemo(() => Object.fromEntries(qs.items.filter((i) => i.default !== undefined).map((i) => [i.key, String(i.default)])), [qs]);
  const [a, setA] = useState<Record<string, string>>(init);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<QuickStartResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: string, v: string) => setA((x) => ({ ...x, [k]: v }));
  const missing = REQUIRED.filter((k) => !a[k]);

  const go = async () => {
    setBusy(true); setErr(null); setRes(null);
    const answers: Record<string, string> = {};
    qs.items.forEach((it) => { if (visible(it, a) && a[it.key]) answers[it.key] = a[it.key]; });
    if (answers.city === OTHER) answers.city = "";
    try {
      const r = await api.quickstart(answers);
      if (!r.ok) setErr(r.message ?? "Could not build the defaults"); else setRes(r);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const groups = useMemo(() => {
    const m = new Map<string, NonNullable<QuickStartResult["defaults"]>>();
    (res?.defaults ?? []).forEach((d) => m.set(d.group, [...(m.get(d.group) ?? []), d]));
    return [...m.entries()];
  }, [res]);

  return (
    <Card title="Quick start: new tank from the city and a few answers">
      <p className="mb-3 text-sm text-steel">
        Start fresh. Choose the city and answer the questions below; everything else is filled from the code tables
        (IS 1893 zone, IS 875 wind speed, API 650 Annex E, IS 1904 presumptive soil values) with the source written next to each value.
        Every method is then sized and checked, and the safe one is chosen. All values stay editable.
      </p>
      {qs.examples && Object.keys(qs.examples).length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-steel">Fill the answers from a project:</span>
          {Object.entries(qs.examples).map(([name, ex]) => (
            <Button key={name} kind="secondary" onClick={() => { setRes(null); setA({ ...init, ...ex, city: ex.city ? ex.city : OTHER }); }}>{name}</Button>
          ))}
        </div>
      )}
      <div className="grid gap-x-6 gap-y-2 md:grid-cols-2">
        {qs.items.filter((it) => visible(it, a)).map((it) => (
          <label key={it.key} className="flex items-center justify-between gap-3 border-t border-line pt-2 text-sm">
            <span>{it.q}{REQUIRED.includes(it.key) && <span className="text-fail"> *</span>}</span>
            <span className="flex items-center gap-1.5">
              {it.kind === "city" ? (
                <select value={a.city ?? ""} onChange={(e) => set("city", e.target.value)}
                  className="w-52 rounded border border-line bg-white px-2 py-1 text-sm">
                  <option value="">—</option>
                  {qs.cities.map((c) => <option key={c}>{c}</option>)}
                  <option>{OTHER}</option>
                </select>
              ) : it.kind === "choice" ? (
                <select value={a[it.key] ?? ""} onChange={(e) => set(it.key, e.target.value)}
                  className="w-52 rounded border border-line bg-white px-2 py-1 text-sm">
                  <option value="">—</option>
                  {(it.choices ?? []).map((c) => <option key={c}>{c}</option>)}
                </select>
              ) : (
                <input value={a[it.key] ?? ""} inputMode="decimal" onChange={(e) => set(it.key, e.target.value)}
                  className={`num w-28 rounded border px-2 py-1 text-right text-sm ${REQUIRED.includes(it.key) && !a[it.key] ? "border-dashed border-fail bg-fail-bg" : "border-line"}`} />
              )}
              <span className="w-10 text-xs text-steel">{it.unit ?? ""}</span>
            </span>
          </label>
        ))}
      </div>
      {a.city && a.city !== OTHER && (
        <p className="mt-2 text-xs text-steel">The seismic zone and basic wind speed are taken from the code lists for {a.city}.</p>
      )}
      <div className="mt-4 flex items-center gap-3">
        <Button onClick={go} disabled={busy || missing.length > 0}>
          {busy ? "Filling defaults and comparing every method… (up to a minute)" : "Fill defaults and find the safe option"}
        </Button>
        {missing.length > 0 && <span className="text-xs text-fail">Needed: city, tank diameter, shell height</span>}
      </div>
      {err && <p className="mt-3 text-sm text-fail">{err}</p>}

      {res?.advice && (
        <>
          <AdvisorResults res={res.advice} onUse={onUse} labelOf={labelOf} />
          {res.notes && res.notes.length > 0 && (
            <ul className="mt-3 list-disc space-y-1 rounded border border-review bg-review-bg py-2 pl-8 pr-3 text-xs text-review">
              {res.notes.map((n) => <li key={n}>{n}</li>)}
            </ul>
          )}
          <details className="mt-3 text-xs" open>
            <summary className="cursor-pointer text-sm font-medium">Default values used ({res.defaults?.length}) and where each comes from</summary>
            {groups.map(([g, rows]) => (
              <div key={g} className="mt-2">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-nc">{g}</div>
                <table className="w-full">
                  <tbody>
                    {rows.map((d) => (
                      <tr key={d.key} className="border-t border-line align-top">
                        <td className="py-1 pr-2 w-56">{d.label}</td>
                        <td className="num py-1 pr-2 w-28 text-right">{typeof d.value === "number" ? fmt(d.value) : d.value} <span className="text-steel">{d.unit}</span></td>
                        <td className="py-1 text-steel">{d.basis}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
          </details>
          <div className="mt-3 flex gap-2">
            {res.chosen_input && <Button onClick={() => onUse(res.chosen_input!)}>Use the recommended design</Button>}
            {res.input && <Button kind="ghost" onClick={() => onUse(res.input!)}>Use the defaults only (size it myself)</Button>}
          </div>
        </>
      )}
    </Card>
  );
}
