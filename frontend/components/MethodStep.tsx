"use client";
import { forMethod, type DesignInput, type Schema } from "@/lib/types";
import { Card } from "./ui";

export function MethodStep({ schema, input, setInput }: {
  schema: Schema; input: DesignInput; setInput: (f: (d: DesignInput) => DesignInput) => void;
}) {
  const meta = input.meta;
  type TextKey = Exclude<keyof DesignInput["meta"], "limits" | "confirmations">;
  const setMeta = (k: TextKey, v: string) => setInput((d) => ({ ...d, meta: { ...d.meta, [k]: v } }));
  const metaFields: [TextKey, string][] = [
    ["project_name", "Project name"], ["project_number", "Project number"], ["tank_id", "Tank ID"], ["revision", "Revision"],
  ];
  return (
    <div className="space-y-5">
      <Card title="Project">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {metaFields.map(([k, label]) => (
            <label key={k} className="text-xs font-medium text-steel">
              {label}
              <input value={String(meta[k] ?? "")} onChange={(e) => setMeta(k, e.target.value)}
                className="mt-1 w-full rounded border border-line px-2 py-1.5 text-sm text-ink" />
            </label>
          ))}
        </div>
      </Card>

      <Card title="Foundation method">
        <p className="mb-3 text-sm text-steel">Choose how the foundation should be built. The checks, explanations and suggested values follow this choice.</p>
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
          {schema.methods.map((m) => {
            const on = meta.method === m.key;
            return (
              <button key={m.key} type="button" onClick={() => setMeta("method", m.key)}
                className={`rounded-md border p-3 text-left transition ${on ? "border-accent bg-[#eaf1f9] ring-1 ring-accent" : "border-line bg-white hover:border-steel"}`}>
                <div className="flex items-start justify-between gap-2">
                  <span className="text-sm font-semibold">{m.label}</span>
                  <span className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${m.supported ? "bg-pass-bg text-pass" : "bg-nc-bg text-nc"}`}>
                    {m.key === "other" ? "Tank checks only" : m.supported ? "Checks available" : "Planned"}
                  </span>
                </div>
                <p className="mt-1 text-xs text-steel">{m.note}</p>
              </button>
            );
          })}
        </div>
      </Card>

      <Card title="What the design search may change">
        <p className="mb-3 text-sm text-steel">
          When a check fails, the software looks for a passing value by changing only these design variables, one step at a time,
          rechecking everything after each step. Switch off anything that must stay as it is, and set the limit it may not go beyond.
        </p>
        <table className="w-full max-w-2xl text-sm">
          <thead className="text-left text-[11px] uppercase tracking-wider text-nc">
            <tr><th className="pb-2 font-medium">May change</th><th className="pb-2 font-medium">Design variable</th><th className="pb-2 font-medium">Limit</th></tr>
          </thead>
          <tbody>
            {schema.search_limits.filter((l) => forMethod(l.methods, meta.method)).map((l) => {
              const cur = meta.limits?.[l.key] ?? {};
              const on = cur.allowed ?? true;
              const set = (patch: object) => setInput((d) => ({ ...d, meta: { ...d.meta, limits: { ...d.meta.limits, [l.key]: { ...(d.meta.limits?.[l.key] ?? {}), ...patch } } } }));
              return (
                <tr key={l.key} className="border-t border-line">
                  <td className="py-1.5"><input type="checkbox" checked={on} onChange={(e) => set({ allowed: e.target.checked })} className="h-4 w-4 accent-[#1d4e89]" /></td>
                  <td className={`py-1.5 ${on ? "" : "text-nc line-through"}`}>{l.label}</td>
                  <td className="py-1.5">
                    <span className="mr-2 text-xs text-steel">{l.which === "max" ? "at most" : "at least"}</span>
                    <input disabled={!on} value={cur[l.which] ?? l.default} onChange={(e) => set({ [l.which]: e.target.value })}
                      className="num w-24 rounded border border-line px-2 py-1 text-right text-sm disabled:bg-nc-bg" />
                    <span className="ml-2 text-xs text-steel">{l.unit}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Card>

      <Card title="Engineer's instructions for this design">
        <p className="mb-2 text-sm text-steel">
          Describe how you want the foundation developed: preferred method, constraints, what may and may not change, site restrictions.
          These notes are saved with every run and printed in the report. They do not change any number.
        </p>
        <textarea value={meta.method_notes} onChange={(e) => setMeta("method_notes", e.target.value)} rows={5}
          placeholder="e.g. Keep ringwall thickness 0.6 m. Footing width may go up to 3.5 m. Ground improvement by stone columns is acceptable; no piles."
          className="w-full rounded border border-line px-3 py-2 text-sm" />
      </Card>
    </div>
  );
}
