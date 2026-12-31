import type { AdvisorResult, QuickStartResult, DocRead, AutoResult, DesignInput, ExtractResult, Geometry, OptimiseResult, RunListItem, RunResult, Schema, Suggestion, Price, ImprovementGuide, CalcSheet, ExplainResult } from "./types";

import { capability, engineCall } from "./engine-browser";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
/** true in the hosted build: the Python engine runs in the browser (Pyodide), no server needed */
export const HOSTED = process.env.NEXT_PUBLIC_ENGINE === "browser";

async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${path}: ${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

async function blob(path: string, body: unknown): Promise<Blob> {
  const res = await fetch(`${BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error(`${path}: ${res.status} ${await res.text()}`);
  return res.blob();
}

/** True when the page runs inside claude.ai, whose save button accepts only common file types (ZIP yes, DXF no). */
export async function savesThroughClaude(): Promise<boolean> {
  return HOSTED && !!(await capability("downloads"));
}

export async function download(b: Blob, name: string): Promise<void> {
  if (HOSTED) {
    const dl = await capability("downloads");
    if (!dl) {
      let framed = false;
      try { framed = window.self !== window.top; } catch { framed = true; }
      if (framed) throw new Error("Downloads are not available to you on this shared page: claude.ai allows them only for "
        + "people in the owner's organization or invited by name. Ask the owner to share it with you by name.");
      anchorDownload(b, name); return;   // own website (e.g. AWS): a normal browser download
    }
    try { await dl.save({ filename: name, data: b }); }
    catch (e) {
      const code = (e as { code?: string }).code;
      if (code === "declined") return;
      throw new Error(code === "rate_limited" ? "A download is already waiting for your confirmation."
        : code === "rejected_extension" || code === "extension_not_enabled" ? `This file type cannot be saved here (${name}).`
        : `Download failed (${code ?? e}).`);
    }
    return;
  }
  anchorDownload(b, name);
}

function anchorDownload(b: Blob, name: string) {
  const url = URL.createObjectURL(b);
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

type DB = any; // eslint-disable-line @typescript-eslint/no-explicit-any
/** Revision store: the page's shared database on claude.ai; on its own website, this browser's storage. */
async function db(): Promise<DB> {
  const d = await capability("db");
  return d ?? localDb;
}

const LS_KEY = "tankfound.runs.v1";
type Row = Record<string, unknown> & { created_at: string };
function readLocal(): Record<string, Row> {
  try { return JSON.parse(localStorage.getItem(LS_KEY) ?? "{}"); } catch { return {}; }
}
function writeLocal(all: Record<string, Row>) {
  try { localStorage.setItem(LS_KEY, JSON.stringify(all)); }
  catch { throw new Error("This browser would not store the revision (storage full or disabled). Use Save file instead."); }
}
const snap = (r?: Row) => ({ exists: !!r, data: () => r });
/* Minimal stand-in for the db calls used below: doc(path).set/get, collection(name).orderBy().limit().get() */
const localDb = {
  local: true,
  doc: (path: string) => {
    const id = path.split("/")[1];
    return {
      set: async (row: Row) => { const all = readLocal(); all[id] = row; writeLocal(all); },
      get: async () => snap(readLocal()[id]),
    };
  },
  collection: () => {
    const q = {
      orderBy: () => q, limit: () => q,
      get: async () => ({ docs: Object.values(readLocal()).sort((a, b) => b.created_at.localeCompare(a.created_at)).map((r) => snap(r)) }),
    };
    return q;
  },
};
export async function revisionsWhere(): Promise<"shared" | "browser" | "server"> {
  if (!HOSTED) return "server";
  return (await capability("db")) ? "shared" : "browser";
}

const hosted = {
  schema: () => engineCall<Schema>("schema"),
  presets: () => engineCall<(DesignInput & { key: string })[]>("presets"),
  run: (inp: DesignInput) => engineCall<RunResult>("run", inp),
  suggest: (inp: DesignInput) => engineCall<Suggestion[]>("suggest", inp),
  calcsheet: (inp: DesignInput) => engineCall<CalcSheet>("calcsheet", inp),
  explainNote: (inp: DesignInput, cause: string, text: string) => engineCall<ExplainResult>("explain_note", inp, { cause, text }),
  auto: (inp: DesignInput) => engineCall<AutoResult>("auto", inp),
  geometry: (inp: DesignInput) => engineCall<Geometry>("geometry", inp),
  optimise: (inp: DesignInput, objective: string) => engineCall<OptimiseResult>("optimise", inp, { objective }),
  price: (inp: DesignInput) => engineCall<Price>("price", inp),
  improvementGuide: (inp: DesignInput, improvement: unknown) => engineCall<ImprovementGuide>("improvement_guide", inp, { improvement }),
  advise: (inp: DesignInput, top: number | null) => engineCall<AdvisorResult>("advise", inp, { top_above_fgl: top }),
  quickstart: (answers: Record<string, string>) => engineCall<QuickStartResult>("quickstart", answers as unknown as DesignInput),
  rebuild: (answers: Record<string, string>, overrides: Record<string, number | string>) =>
    engineCall<QuickStartResult>("rebuild", { answers, overrides } as unknown as DesignInput),
  redesign: (answers: Record<string, string>, overrides: Record<string, number | string>, reserve?: number) =>
    engineCall<QuickStartResult>("redesign", { answers, overrides, reserve: reserve || null } as unknown as DesignInput),
  readDocument: async (file: File): Promise<DocRead> => {
    const buf = new Uint8Array(await file.arrayBuffer());
    let bin = "";
    for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
    return engineCall<DocRead>("read_document", { name: file.name, b64: btoa(bin) } as unknown as DesignInput);
  },
  reportPdf: async (inp: DesignInput) => new Blob([await engineCall<Uint8Array<ArrayBuffer>>("pdf", inp)], { type: "application/pdf" }),
  reportXlsx: async (inp: DesignInput) => new Blob([await engineCall<Uint8Array<ArrayBuffer>>("xlsx", inp)]),
  reportDxf: async (inp: DesignInput) => new Blob([await engineCall<Uint8Array<ArrayBuffer>>("dxf", inp)], { type: "application/dxf" }),
  reportDxfZip: async (inp: DesignInput) => new Blob([await engineCall<Uint8Array<ArrayBuffer>>("dxfzip", inp)], { type: "application/zip" }),
  reportCalc: async (inp: DesignInput) => new Blob([await engineCall<Uint8Array<ArrayBuffer>>("calcpdf", inp)], { type: "application/pdf" }),
  reportSheets: async (inp: DesignInput) => new Blob([await engineCall<Uint8Array<ArrayBuffer>>("sheetspdf", inp)], { type: "application/pdf" }),
  saveRun: async (inp: DesignInput, note: string) => {
    const [hash, res, d] = await Promise.all([engineCall<string>("hash", inp), engineCall<RunResult>("run", inp), db()]);
    const id = (crypto.randomUUID?.() ?? String(Date.now())).replace(/-/g, "");
    await d.doc(`runs/${id}`).set({
      id, created_at: new Date().toISOString(), engine_version: "0.5.0 (browser)", note,
      tank_id: inp.meta.tank_id, revision: inp.meta.revision, input_snapshot_sha256: hash,
      summary: res.summary, input_snapshot: JSON.stringify(inp),
    });
    return { id, input_snapshot_sha256: hash };
  },
  listRuns: async () => {
    const snap = await (await db()).collection("runs").orderBy("created_at", "desc").limit(100).get();
    return snap.docs.map((x: { data: () => RunListItem }) => { const r = { ...x.data() } as RunListItem & { input_snapshot?: string }; delete r.input_snapshot; return r; });
  },
  getRun: async (id: string) => {
    const snap = await (await db()).doc(`runs/${id}`).get();
    if (!snap.exists) throw new Error("Revision not found");
    return { input_snapshot: JSON.parse(snap.data().input_snapshot) as DesignInput };
  },
  extract: async (): Promise<ExtractResult> => {
    throw new Error("Document import needs the server version of the engine (with ANTHROPIC_API_KEY).");
  },
};

const server = {
  schema: () => call<Schema>("/design/schema"),
  presets: () => call<(DesignInput & { key: string })[]>("/design/presets"),
  run: (inp: DesignInput) => call<RunResult>("/design/run", inp),
  suggest: (inp: DesignInput) => call<Suggestion[]>("/design/suggest", inp),
  calcsheet: (inp: DesignInput) => call<CalcSheet>("/design/calcsheet", inp),
  explainNote: (inp: DesignInput, cause: string, text: string) => call<ExplainResult>("/design/explain-note", { input: inp, cause, text }),
  auto: (inp: DesignInput) => call<AutoResult>("/design/auto", inp),
  geometry: (inp: DesignInput) => call<Geometry>("/design/geometry", inp),
  optimise: (inp: DesignInput, objective: string) => call<OptimiseResult>(`/design/optimise?objective=${objective}`, inp),
  price: (inp: DesignInput) => call<Price>("/design/price", inp),
  improvementGuide: (inp: DesignInput, improvement: unknown) => call<ImprovementGuide>("/design/improvement-guide", { input: inp, improvement }),
  advise: (inp: DesignInput, top: number | null) =>
    call<AdvisorResult>(`/design/advise${top === null ? "" : `?top_above_fgl=${top}`}`, inp),
  quickstart: (answers: Record<string, string>) => call<QuickStartResult>("/design/quickstart", answers),
  rebuild: (answers: Record<string, string>, overrides: Record<string, number | string>) => call<QuickStartResult>("/design/rebuild", { answers, overrides }),
  redesign: (answers: Record<string, string>, overrides: Record<string, number | string>, reserve?: number) =>
    call<QuickStartResult>("/design/redesign", { answers, overrides, reserve: reserve || null }),
  readDocument: async (file: File): Promise<DocRead> => {
    const fd = new FormData(); fd.append("file", file);
    const res = await fetch(`${BASE}/documents/read`, { method: "POST", body: fd });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  reportPdf: (inp: DesignInput) => blob("/design/report.pdf", inp),
  reportXlsx: (inp: DesignInput) => blob("/design/report.xlsx", inp),
  reportDxf: (inp: DesignInput) => blob("/design/drawing.dxf", inp),
  reportDxfZip: (inp: DesignInput) => blob("/design/drawing.zip", inp),
  reportSheets: (inp: DesignInput) => blob("/design/drawing.pdf", inp),
  reportCalc: (inp: DesignInput) => blob("/design/calcsheet.pdf", inp),
  saveRun: (inp: DesignInput, note: string) => call<{ id: string; input_snapshot_sha256: string }>(`/runs?note=${encodeURIComponent(note)}`, inp),
  listRuns: () => call<RunListItem[]>("/runs"),
  getRun: (id: string) => call<{ input_snapshot: DesignInput }>(`/runs/${id}`),
  extract: async (file: File, current: Record<string, unknown>) => {
    const fd = new FormData();
    fd.append("file", file); fd.append("current", JSON.stringify(current));
    const res = await fetch(`${BASE}/documents/extract`, { method: "POST", body: fd });
    if (!res.ok) throw new Error((await res.json().catch(() => ({ detail: res.statusText }))).detail);
    return res.json() as Promise<ExtractResult>;
  },
};

export const api = HOSTED ? hosted : server;

export const SUGGESTED_SOURCE = "Suggested by design engine";
