"use client";
/**
 * Ask about this design.
 *
 * The AI only explains. Every number, PASS/FAIL and clause comes from the deterministic engine: the page sends the
 * design data with each question, and when the person asks "what if ... changed", Claude calls `what_if`, which runs
 * the engine on the changed input, shows that design in the 3D model and checks, and returns the before/after
 * results for Claude to explain. "Try a change" does the same without AI (works where Claude is not available).
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Check, DesignInput, FieldDef, RunResult } from "@/lib/types";

type Turn = { role: "user" | "assistant"; content: string };
type Diff = {
  changed: { key: string; label: string; unit: string; from: unknown; to: number }[];
  counts_before: Record<string, number>; counts_after: Record<string, number>;
  checks: { id: string; name: string; unit: string; before: string; after: string; demand_before: number | null; demand_after: number | null; capacity_before: number | null; capacity_after: number | null; util_before: number | null; util_after: number | null }[];
  fails_after: string[];
};

interface ClaudeRuntime { use: (name: string) => Promise<unknown> }
type Sample = ((input: string | Turn[], o?: Record<string, unknown>) => Promise<{ text: string; truncated: boolean }>) & {
  limits: () => Promise<{ tools?: { maxCount: number } }>;
};

const r2 = (x: number | null | undefined) => (x == null || !Number.isFinite(x) ? null : Math.round(x * 1000) / 1000);
const pct = (u: number | null) => (u == null ? "" : ` ${Math.round(u * 100)}%`);

function counts(checks: Check[]) {
  const c: Record<string, number> = { PASS: 0, FAIL: 0, NOT_CHECKED: 0 };
  for (const k of checks) c[k.status] = (c[k.status] ?? 0) + 1;
  return c;
}

function diffRuns(a: RunResult, b: RunResult, changed: Diff["changed"]): Diff {
  const before = new Map(a.checks.map((c) => [c.check_id, c]));
  const rows: Diff["checks"] = [];
  for (const c of b.checks) {
    const o = before.get(c.check_id);
    const moved = !o || o.status !== c.status || Math.abs((o.utilisation ?? 0) - (c.utilisation ?? 0)) > 0.005;
    if (!moved) continue;
    rows.push({
      id: c.check_id, name: c.name, unit: c.unit, before: o ? `${o.status}${pct(o.utilisation)}` : "-", after: `${c.status}${pct(c.utilisation)}`,
      demand_before: r2(o?.demand), demand_after: r2(c.demand), capacity_before: r2(o?.capacity), capacity_after: r2(c.capacity),
      util_before: r2(o?.utilisation), util_after: r2(c.utilisation),
    });
  }
  rows.sort((x, y) => Math.abs((y.util_after ?? 0) - (y.util_before ?? 0)) - Math.abs((x.util_after ?? 0) - (x.util_before ?? 0)));
  return {
    changed, counts_before: counts(a.checks), counts_after: counts(b.checks), checks: rows.slice(0, 20),
    fails_after: b.checks.filter((c) => c.status === "FAIL").map((c) => `${c.check_id} ${c.name}`),
  };
}

/** The design as compact text for the AI: every input with its source, every check with its numbers. */
function designText(inp: DesignInput, run: RunResult | null, fields: FieldDef[]): string {
  const fd = new Map(fields.map((f) => [f.key, f]));
  const vals = Object.entries(inp.values).map(([k, v]) => {
    const f = fd.get(k);
    return `${k} | ${f?.label ?? k} | ${String(v.value)} ${f?.unit ?? ""} | source: ${String((v as { source?: string }).source ?? "").slice(0, 80)}${f?.design_variable ? " | design variable" : ""}`;
  });
  const checks = (run?.checks ?? []).map((c) =>
    `${c.check_id} | ${c.name} | ${c.status} | demand ${r2(c.demand)} ${c.comparator} capacity ${r2(c.capacity)} ${c.unit} | utilisation ${r2(c.utilisation)} | case ${c.load_case} | ${c.clause ? `${c.clause.standard} ${c.clause.reference}` : ""}`);
  return [
    `Tank ${inp.meta.tank_id || ""}, foundation method: ${inp.meta.method}. Project: ${inp.meta.project_name || "-"}.`,
    `Readiness: ${run?.readiness?.badge ?? "-"} (${run?.readiness?.note ?? ""})`,
    "INPUTS (key | label | value unit | source):", ...vals,
    "CHECKS (id | name | status | demand vs capacity | utilisation | load case | clause):", ...checks,
    run?.warnings?.length ? "WARNINGS: " + run.warnings.join(" / ") : "",
  ].join("\n");
}

const RULES = `You are the engineering assistant inside a tank foundation design app (API 650 tanks; IS 456, IS 875-3, IS 1893, IS 6403, IS 8009, IS 3370; ACI 318 anchors). The app's calculation engine is deterministic and is the only source of numbers.

Rules:
1. Every number, PASS/FAIL status and clause you state must come from DESIGN DATA below or from a tool result. Never invent or estimate engineering values, formulas or clause numbers. If the data does not hold something, say the app does not hold it and what input would give it.
2. When the person asks what happens if a value changes ("what if", "change", "increase", "reduce", "use M30", "make the wall 0.8"), call what_if with the input keys and new values (SI units as in DESIGN DATA: m, kPa, MPa, mm for bar/bolt diameters and spacings). Do not predict the result yourself. The change is then shown in the 3D model; failing parts turn red.
3. After what_if, explain: what changed (from -> to), which checks moved (before -> after with demand, capacity, units), WHY in plain physics (load path, lever arm, area, stiffness), and what to do about any FAIL. To support a fix, test it with what_if rather than guessing.
4. To explain how a check is calculated, call explain_check and walk through its steps with the formulas, substitutions, values and the clause they give.
5. If the person wants to go back, call undo_what_if.
6. Statuses are only PASS, FAIL and NOT_CHECKED. Do not mention approval or sign-off. Say plainly that a FAIL must be fixed before building.
7. Be clear and short: a one-line answer first, then numbered points with the numbers and units. Use the person's language. Plain text only, no Markdown headings or tables.
8. General engineering questions (what is hoop tension, why a ringwall, what is SBC) may be answered from knowledge, as concepts, tied to this design's numbers where possible.`;

export default function AskAssistant({ inp, run, fields, onApply }: {
  inp: DesignInput; run: RunResult | null; fields: FieldDef[];
  onApply: (next: DesignInput) => Promise<void>;
}) {
  const [sample, setSample] = useState<Sample | null>(null);
  const [aiState, setAiState] = useState<"loading" | "ready" | "off">("loading");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [live, setLive] = useState("");
  const [box, setBox] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [diff, setDiff] = useState<Diff | null>(null);
  const [history, setHistory] = useState<DesignInput[]>([]);
  const ctl = useRef<AbortController | null>(null);
  const cur = useRef({ inp, run });
  cur.current = { inp, run };

  const numeric = useMemo(() => fields.filter((f) => f.kind !== "choice" && inp.values[f.key] !== undefined
    && Number.isFinite(Number(inp.values[f.key]?.value))), [fields, inp]);
  const byKey = useMemo(() => new Map(fields.map((f) => [f.key, f])), [fields]);
  const [tk, setTk] = useState("");
  const [tv, setTv] = useState("");

  useEffect(() => {
    let off = false;
    const c = (window as unknown as { claude?: ClaudeRuntime }).claude;
    if (!c) { setAiState("off"); return; }
    c.use("sample").then(async (s) => {
      if (off) return;
      if (!s) { setAiState("off"); return; }
      const lim = await (s as Sample).limits().catch(() => null);
      if (off) return;
      if (!lim?.tools) { setAiState("off"); return; }
      setSample(() => s as Sample); setAiState("ready");
    }).catch(() => !off && setAiState("off"));
    return () => { off = true; };
  }, []);

  /** Run the engine on changed values, show the result in 3D and the checks, return the comparison. */
  const whatIf = async (changes: { key: string; value: number }[]): Promise<Diff> => {
    const { inp: base, run: baseRun } = cur.current;
    if (!changes.length) throw new Error("No changes given");
    const values = { ...base.values };
    const changed: Diff["changed"] = [];
    for (const { key, value } of changes) {
      const f = byKey.get(key);
      if (!f) throw new Error(`Unknown input key ${key}. Use a key from DESIGN DATA.`);
      if (f.kind === "choice") throw new Error(`${key} is a choice; change it in the Values used tab.`);
      const v = Number(value);
      if (!Number.isFinite(v)) throw new Error(`${key}: not a number`);
      if (f.bounds && (v < f.bounds[0] || v > f.bounds[1])) throw new Error(`${key}: ${v} is outside the allowed range ${f.bounds[0]} to ${f.bounds[1]} ${f.unit}`);
      changed.push({ key, label: f.label, unit: f.unit, from: values[key]?.value ?? null, to: v });
      values[key] = { ...(values[key] ?? {}), value: v, source: "What-if change (your input)" } as DesignInput["values"][string];
    }
    const next: DesignInput = { ...base, values };
    const before = baseRun ?? (await api.run(base));
    const after = await api.run(next);
    if (Object.keys(after.input_errors ?? {}).length)
      throw new Error("The engine refused the input: " + Object.entries(after.input_errors).map(([k, e]) => `${k}: ${e}`).join("; "));
    const d = diffRuns(before, after, changed);
    setHistory((h) => [...h, base]);
    setDiff(d);
    await onApply(next);
    return d;
  };

  const undo = async () => {
    const prev = history[history.length - 1];
    if (!prev) throw new Error("Nothing to undo");
    setHistory((h) => h.slice(0, -1));
    setDiff(null);
    await onApply(prev);
    return "Back to the design before the last change.";
  };

  const tools = [
    {
      name: "what_if",
      description: "Change one or more input values, run the app's calculation engine, and show that design in the 3D model and the checks. Returns what changed and every check whose status or utilisation moved (before and after, with demand, capacity and units) and the checks that fail afterwards.",
      inputSchema: {
        type: "object",
        properties: { changes: { type: "array", items: { type: "object", properties: { key: { type: "string", description: "input key from DESIGN DATA, e.g. wall_t" }, value: { type: "number" } }, required: ["key", "value"] } } },
        required: ["changes"],
      },
      execute: async (input: { [k: string]: unknown }) => {
        const ch = Array.isArray(input.changes) ? input.changes : [];
        return whatIf(ch.map((c: { key?: unknown; value?: unknown }) => ({ key: String(c.key), value: Number(c.value) })));
      },
    },
    {
      name: "explain_check",
      description: "Return how one check is calculated: each step's name, formula, substitution, value, unit and code clause, plus the app's explanation. Use for 'how is X calculated' or 'why does X fail'.",
      inputSchema: { type: "object", properties: { check_id: { type: "string" } }, required: ["check_id"] },
      execute: async (input: { [k: string]: unknown }) => {
        const c = cur.current.run?.checks.find((k) => k.check_id === String(input.check_id));
        if (!c) throw new Error(`No check ${String(input.check_id)} in this design`);
        return {
          id: c.check_id, name: c.name, status: c.status, demand: r2(c.demand), capacity: r2(c.capacity), unit: c.unit, utilisation: r2(c.utilisation),
          clause: c.clause ? `${c.clause.standard} ${c.clause.reference} (${c.clause.edition})` : null,
          steps: c.steps.slice(0, 30).map((s) => ({ name: s.name, formula: s.formula, substitution: s.substitution.slice(0, 160), value: r2(s.value), unit: s.unit, clause: s.clause ? `${s.clause.standard} ${s.clause.reference}` : undefined, note: s.note?.slice(0, 120) || undefined })),
          explanation: c.explanation, fixes: c.corrective_actions.slice(0, 5),
        };
      },
    },
    { name: "undo_what_if", description: "Go back to the design before the last what_if change (also in the 3D model).", execute: async () => undo() },
  ];

  const ask = async (q: string) => {
    if (!sample || !q.trim() || busy) return;
    const mine: Turn[] = [...turns, { role: "user", content: q.trim() }];
    setTurns(mine); setBox(""); setBusy(true); setNote(""); setLive("Thinking…");
    ctl.current = new AbortController();
    const data = designText(cur.current.inp, cur.current.run, fields);
    const input: Turn[] = [{ role: "user", content: `${RULES}\n\nDESIGN DATA (from the engine, current):\n${data}` }, ...mine.slice(-10)];
    try {
      const { text, truncated } = await sample(input, {
        tools, signal: ctl.current.signal,
        onText: ({ text }: { text: string }) => setLive(text),
      });
      setTurns([...mine, { role: "assistant", content: text }]);
      if (truncated) setNote("The answer was cut short. Ask about one thing at a time.");
    } catch (e) {
      const err = e as { code?: string; text?: string };
      if (err.text) setTurns([...mine, { role: "assistant", content: err.text + " …" }]);
      if (err.code === "not_granted" || err.code === "sampling_disabled" || err.code === "not_declared" || err.code === "tools_unavailable") {
        setAiState("off"); setNote("Claude is not available here. Use Try a change below; the engine and 3D work the same.");
      } else if (err.code === "rate_limited") setNote("Too many questions for now. Try again in a little while.");
      else if (err.code !== "cancelled") setNote("The answer could not be completed. Try again.");
    } finally { setBusy(false); setLive(""); }
  };

  const tryChange = async () => {
    setNote("");
    try { setBusy(true); await whatIf([{ key: tk, value: Number(tv) }]); }
    catch (e) { setNote((e as Error).message); }
    finally { setBusy(false); }
  };

  const examples = ["Why is this foundation safe?", "What if the ringwall is 0.8 m thick?", "What happens if the soil SBC is only 120 kPa?",
    "How is the settlement calculated?", "Which check is closest to failing and how do I improve it?"];

  return (
    <section className="rounded-2xl border border-line bg-white shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line px-6 py-4">
        <div>
          <h2 className="text-lg font-semibold">Ask about this design</h2>
          <p className="text-sm text-steel">Ask any doubt. For &ldquo;what if I change …&rdquo; the engine recalculates and the 3D model below shows the new design, failing parts in red.</p>
        </div>
        {history.length > 0 && <button type="button" disabled={busy} onClick={() => undo().catch((e) => setNote((e as Error).message))}
          className="rounded-lg border border-line px-3 py-1.5 text-sm hover:bg-paper disabled:opacity-50">Undo last change</button>}
      </div>
      <div className="space-y-4 px-6 py-5">
        {aiState === "ready" && (
          <>
            {turns.length === 0 && (
              <div className="flex flex-wrap gap-2">
                {examples.map((x) => <button key={x} type="button" disabled={busy} onClick={() => ask(x)}
                  className="rounded-full border border-line bg-paper px-3 py-1 text-sm hover:border-accent">{x}</button>)}
              </div>
            )}
            <div className="max-h-[420px] space-y-3 overflow-auto">
              {turns.map((t, i) => (
                <div key={i} className={t.role === "user" ? "ml-auto max-w-[80%] rounded-xl bg-accent/10 px-4 py-2 text-sm" : "max-w-[92%] whitespace-pre-wrap rounded-xl border border-line px-4 py-3 text-sm leading-relaxed"}>{t.content}</div>
              ))}
              {busy && live && <div className="max-w-[92%] whitespace-pre-wrap rounded-xl border border-line px-4 py-3 text-sm leading-relaxed text-steel">{live}</div>}
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(box); }}>
              <input value={box} onChange={(e) => setBox(e.target.value)} placeholder="e.g. What if I use M30 concrete and a 2.4 m footing?"
                className="flex-1 rounded-lg border border-line px-3 py-2 text-sm" />
              {busy ? <button type="button" onClick={() => ctl.current?.abort()} className="rounded-lg border border-line px-4 py-2 text-sm">Stop</button>
                : <button type="submit" className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white hover:bg-[#163d6c]">Ask</button>}
            </form>
            <p className="text-xs text-steel">Answers use your Claude account. Numbers and PASS/FAIL come from the calculation engine, not from the AI.</p>
          </>
        )}
        {aiState === "loading" && <p className="text-sm text-steel">Connecting to Claude…</p>}
        {aiState === "off" && <p className="text-sm text-steel">The AI assistant works when this app is opened in Claude. Here you can still try any change: the engine recalculates and the 3D model updates.</p>}

        <div className="rounded-xl bg-paper p-4">
          <p className="mb-2 text-sm font-medium">Try a change</p>
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-xs text-steel">Value
              <select value={tk} onChange={(e) => { setTk(e.target.value); setTv(String(inp.values[e.target.value]?.value ?? "")); }}
                className="block w-72 rounded-md border border-line bg-white px-2 py-1.5 text-sm">
                <option value="">Choose a value…</option>
                {numeric.map((f) => <option key={f.key} value={f.key}>{f.label} ({String(inp.values[f.key]?.value)} {f.unit})</option>)}
              </select></label>
            <label className="text-xs text-steel">New value {tk && byKey.get(tk)?.unit ? `(${byKey.get(tk)?.unit})` : ""}
              <input value={tv} onChange={(e) => setTv(e.target.value)} className="block w-32 rounded-md border border-line bg-white px-2 py-1.5 text-sm" /></label>
            <button type="button" disabled={!tk || busy || tv === ""} onClick={tryChange}
              className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Recalculate and show in 3D</button>
          </div>
        </div>

        {diff && (
          <div className="rounded-xl border border-line p-4 text-sm">
            <p className="font-medium">
              {diff.changed.map((c) => `${c.label}: ${String(c.from)} → ${c.to} ${c.unit}`).join("; ")}
            </p>
            <p className="mt-1 text-steel">PASS {diff.counts_before.PASS} → {diff.counts_after.PASS}, FAIL {diff.counts_before.FAIL} → <span className={diff.counts_after.FAIL ? "font-semibold text-fail" : "font-semibold text-pass"}>{diff.counts_after.FAIL}</span>. The 3D model and the checks now show this design.</p>
            {diff.checks.length > 0 && (
              <table className="mt-3 w-full text-left text-xs">
                <thead className="text-steel"><tr><th className="py-1">Check</th><th>Before</th><th>After</th><th>Demand</th><th>Capacity</th></tr></thead>
                <tbody>
                  {diff.checks.map((r) => (
                    <tr key={r.id} className="border-t border-line">
                      <td className="py-1 pr-2">{r.name}</td>
                      <td>{r.before}</td>
                      <td className={r.after.startsWith("FAIL") ? "font-semibold text-fail" : r.after.startsWith("PASS") ? "text-pass" : ""}>{r.after}</td>
                      <td>{r.demand_before ?? "-"} → {r.demand_after ?? "-"} {r.unit}</td>
                      <td>{r.capacity_before ?? "-"} → {r.capacity_after ?? "-"} {r.unit}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
        {note && <p className="text-sm text-fail">{note}</p>}
      </div>
    </section>
  );
}
