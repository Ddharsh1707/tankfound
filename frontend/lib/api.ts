import type { AutoResult, DesignInput, ExtractResult, Geometry, OptimiseResult, RunListItem, RunResult, Schema, Suggestion } from "./types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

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

export function download(b: Blob, name: string) {
  const url = URL.createObjectURL(b);
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export const api = {
  schema: () => call<Schema>("/design/schema"),
  presets: () => call<(DesignInput & { key: string })[]>("/design/presets"),
  run: (inp: DesignInput) => call<RunResult>("/design/run", inp),
  suggest: (inp: DesignInput) => call<Suggestion[]>("/design/suggest", inp),
  auto: (inp: DesignInput) => call<AutoResult>("/design/auto", inp),
  geometry: (inp: DesignInput) => call<Geometry>("/design/geometry", inp),
  optimise: (inp: DesignInput, objective: string) => call<OptimiseResult>(`/design/optimise?objective=${objective}`, inp),
  reportPdf: (inp: DesignInput) => blob("/design/report.pdf", inp),
  reportXlsx: (inp: DesignInput) => blob("/design/report.xlsx", inp),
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

export const SUGGESTED_SOURCE = "Suggested by design engine; engineer to approve";
