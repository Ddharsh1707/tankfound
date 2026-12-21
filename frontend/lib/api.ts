import type { AutoResult, DesignInput, Geometry, RunResult, Schema, Suggestion } from "./types";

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

export const api = {
  schema: () => call<Schema>("/design/schema"),
  presets: () => call<(DesignInput & { key: string })[]>("/design/presets"),
  run: (inp: DesignInput) => call<RunResult>("/design/run", inp),
  suggest: (inp: DesignInput) => call<Suggestion[]>("/design/suggest", inp),
  auto: (inp: DesignInput) => call<AutoResult>("/design/auto", inp),
  geometry: (inp: DesignInput) => call<Geometry>("/design/geometry", inp),
};

export const SUGGESTED_SOURCE = "Suggested by design engine; engineer to approve";
