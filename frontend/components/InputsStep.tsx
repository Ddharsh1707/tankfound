"use client";
import { z } from "zod";
import { forMethod, type DesignInput, type FieldDef, type Schema, type TableValue } from "@/lib/types";
import { SUGGESTED_SOURCE } from "@/lib/api";
import { Button, Card } from "./ui";

export function fieldError(f: FieldDef, raw: number | string | null, source: string): string | null {
  if (raw === null || raw === "") return null;
  if (f.kind === "choice") return f.choices.includes(String(raw)) ? null : `choose one of ${f.choices.join(", ")}`;
  const n = z.coerce.number().refine(Number.isFinite, "not a number").safeParse(raw);
  if (!n.success) return "not a number";
  const x = n.data;
  if (f.kind === "positive" && x <= 0) return "must be > 0";
  if ((f.kind === "nonneg" || f.kind === "int") && x < 0) return "must be ≥ 0";
  if (f.kind === "int" && !Number.isInteger(x)) return "whole number";
  if (f.kind === "fraction" && !(x >= 0 && x < 0.5)) return "must be in [0, 0.5)";
  if (f.needs_source_if_not !== null && x !== f.needs_source_if_not && !source.trim()) return `needs a source if ≠ ${f.needs_source_if_not}`;
  return null;
}

export function InputsStep({ schema, input, setInput, serverErrors }: {
  schema: Schema; input: DesignInput; setInput: (f: (d: DesignInput) => DesignInput) => void;
  serverErrors: Record<string, string>;
}) {
  const setField = (k: string, patch: Partial<DesignInput["values"][string]>) =>
    setInput((d) => ({ ...d, values: { ...d.values, [k]: { ...(d.values[k] ?? { value: null, verified: false, source: "" }), ...patch } } }));

  const verifyGroup = (g: string, on: boolean) =>
    setInput((d) => {
      const values = { ...d.values };
      schema.fields.filter((f) => f.group === g && forMethod(f.methods, d.meta.method)).forEach((f) => {
        if (values[f.key]?.value !== null && values[f.key]?.value !== undefined && values[f.key]?.value !== "")
          values[f.key] = { ...values[f.key], verified: on };
      });
      return { ...d, values };
    });

  return (
    <div className="space-y-5">
      <p className="text-sm text-steel">
        Enter every value with its source. Tick <b>Verified</b> only when the value is checked against the source document.
        Empty fields are never filled in by the software; the checks that need them show as <i>Not checked</i>.
        Only the fields the selected foundation method uses are shown.
      </p>
      {schema.groups.map((g) => {
        const fields = schema.fields.filter((f) => f.group === g.key && forMethod(f.methods, input.meta.method));
        if (fields.length === 0) return null;
        return (
          <Card key={g.key} title={g.label} right={
            <div className="flex gap-1"><Button kind="ghost" onClick={() => verifyGroup(g.key, true)}>Verify all filled</Button></div>}>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-[11px] uppercase tracking-wider text-nc">
                  <tr><th className="pb-2 pr-3 font-medium">Parameter</th><th className="pb-2 pr-3 font-medium">Value</th>
                    <th className="pb-2 pr-3 font-medium">Unit</th><th className="pb-2 pr-3 font-medium">Source / document, page</th>
                    <th className="pb-2 font-medium">Verified</th></tr>
                </thead>
                <tbody>
                  {fields.map((f) => {
                    const fv = input.values[f.key] ?? { value: null, verified: false, source: "" };
                    const err = fieldError(f, fv.value, fv.source) ?? serverErrors[f.key] ?? null;
                    const missing = fv.value === null || fv.value === "";
                    const suggested = fv.source === SUGGESTED_SOURCE;
                    return (
                      <tr key={f.key} className="border-t border-line align-top">
                        <td className="py-1.5 pr-3">
                          <div className="font-medium">{f.label}</div>
                          {f.help && <div className="text-xs text-nc">{f.help}</div>}
                          {f.design_variable && <div className="text-[10px] font-semibold uppercase tracking-wider text-accent">design variable</div>}
                        </td>
                        <td className="py-1.5 pr-3">
                          {f.kind === "choice" ? (
                            <select value={String(fv.value ?? "")} onChange={(e) => setField(f.key, { value: e.target.value || null })}
                              className="w-36 rounded border border-line bg-white px-2 py-1 text-sm">
                              <option value="">—</option>
                              {f.choices.map((c) => <option key={c}>{c}</option>)}
                            </select>
                          ) : (
                            <input value={fv.value ?? ""} inputMode="decimal"
                              onChange={(e) => setField(f.key, { value: e.target.value === "" ? null : e.target.value, verified: false })}
                              className={`num w-36 rounded border px-2 py-1 text-right text-sm ${err ? "border-fail bg-fail-bg" : missing ? "border-dashed border-nc bg-nc-bg" : suggested ? "border-accent bg-[#eaf1f9]" : "border-line"}`} />
                          )}
                          {err && <div className="mt-0.5 text-xs text-fail">{err}</div>}
                          {suggested && <div className="mt-0.5 text-xs text-accent">suggested, needs approval</div>}
                        </td>
                        <td className="py-1.5 pr-3 text-xs text-steel">{f.unit}</td>
                        <td className="py-1.5 pr-3">
                          <input value={fv.source} onChange={(e) => setField(f.key, { source: e.target.value })}
                            className="w-full min-w-[14rem] rounded border border-line px-2 py-1 text-xs" />
                        </td>
                        <td className="py-1.5 text-center">
                          <input type="checkbox" checked={fv.verified} disabled={missing}
                            onChange={(e) => setField(f.key, { verified: e.target.checked })} className="h-4 w-4 accent-[#1f7a4d]" />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        );
      })}
      {(["shell_courses", "soil_layers"] as const).map((t) => (
        <TableEditor key={t} name={t} schema={schema} value={input[t]}
          onChange={(v) => setInput((d) => ({ ...d, [t]: v }))} />
      ))}
    </div>
  );
}

function TableEditor({ name, schema, value, onChange }: {
  name: "shell_courses" | "soil_layers"; schema: Schema; value: TableValue; onChange: (v: TableValue) => void;
}) {
  const def = schema.tables[name];
  const setCell = (i: number, k: string, v: string) =>
    onChange({ ...value, verified: false, rows: value.rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)) });
  return (
    <Card title={def.label} right={<Button kind="secondary" onClick={() => onChange({ ...value, rows: [...value.rows, {}] })}>Add row</Button>}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-[11px] uppercase tracking-wider text-nc">
            <tr><th className="pb-2 pr-2 font-medium">#</th>
              {def.columns.map((c) => <th key={c.key} className="pb-2 pr-2 font-medium">{c.label}{c.unit && c.unit !== "-" ? ` (${c.unit})` : ""}</th>)}
              <th /></tr>
          </thead>
          <tbody>
            {value.rows.map((r, i) => (
              <tr key={i} className="border-t border-line">
                <td className="py-1 pr-2 text-xs text-nc">{i + 1}</td>
                {def.columns.map((c) => (
                  <td key={c.key} className="py-1 pr-2">
                    <input value={(r[c.key] ?? "") as string} onChange={(e) => setCell(i, c.key, e.target.value)}
                      className={`${c.key === "name" ? "w-32" : "num w-24 text-right"} rounded border border-line px-2 py-1 text-sm`} />
                  </td>
                ))}
                <td><Button kind="ghost" onClick={() => onChange({ ...value, rows: value.rows.filter((_, j) => j !== i) })}>Remove</Button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-4 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" checked={value.verified} className="h-4 w-4 accent-[#1f7a4d]"
          onChange={(e) => onChange({ ...value, verified: e.target.checked })} />Table verified</label>
        <input value={value.source} onChange={(e) => onChange({ ...value, source: e.target.value })} placeholder="Source document, page"
          className="min-w-[20rem] flex-1 rounded border border-line px-2 py-1 text-xs" />
      </div>
    </Card>
  );
}
