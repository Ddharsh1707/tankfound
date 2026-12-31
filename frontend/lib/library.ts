/* Saved designs and documents.

   Inside claude.ai: a shared library in the artifact's database, visible to everyone who opens the link. Saving into
   it is allowed by claude.ai only for people in the owner's organization or invited with edit rights; for anyone
   else a save goes to this browser. On the website version: this browser (IndexedDB).

   Collections: tf_projects, tf_designs, tf_docs (metadata) and tf_chunks (file bytes, base64 in pieces). */
import { capability } from "./engine-browser";

export type Where = "shared" | "browser";
export type Project = { id: string; name: string; client?: string; site?: string; created_at: string; where?: Where };
export type Status = "draft" | "checks_fail" | "open" | "ready" | "issued" | "hold";
export type Design = {
  id: string; project_id: string; tank_tag: string; title: string; note: string; status: Status; status_manual: boolean;
  pass: number; fail: number; nc: number; method: string; method_name: string; D: number | null; H: number | null;
  city: string; created_at: string; updated_at: string; state_key: string; state_n: number; where?: Where;
};
export type Doc = {
  id: string; design_id: string; name: string; kind: string; size: number; type: string; created_at: string;
  blob_key: string; blob_n: number; where?: Where;
};
type Kind = "tf_projects" | "tf_designs" | "tf_docs" | "tf_chunks";
type Row = Record<string, unknown> & { id: string };

export const STATUSES: { key: Status; title: string }[] = [
  { key: "draft", title: "Draft" }, { key: "checks_fail", title: "Checks fail" }, { key: "open", title: "Items open" },
  { key: "ready", title: "Ready to build" }, { key: "issued", title: "Issued" }, { key: "hold", title: "On hold" },
];
export const DOC_KINDS = ["Soil report", "Vendor GA / datasheet", "Issued calculation", "Drawing", "App report", "Other"];
export const MAX_FILE = 15 * 1024 * 1024;
const CHUNK = 200_000;                                  // base64 characters per stored piece (a record holds at most 256 KiB)

export const newId = () => (crypto.randomUUID?.() ?? `${Date.now()}${Math.random()}`).replace(/[^a-zA-Z0-9]/g, "").slice(0, 24);
export const now = () => new Date().toISOString();

/* ------------------------------------------------------------------ stores */
interface Store {
  where: Where;
  list(k: Kind): Promise<Row[]>;
  get(k: Kind, id: string): Promise<Row | null>;
  put(k: Kind, row: Row): Promise<void>;
  del(k: Kind, id: string): Promise<void>;
}

function idb(): Promise<IDBDatabase> {
  return new Promise((res, rej) => {
    const r = indexedDB.open("tankfound-library", 1);
    r.onupgradeneeded = () => {
      for (const k of ["tf_projects", "tf_designs", "tf_docs", "tf_chunks"]) r.result.createObjectStore(k, { keyPath: "id" });
    };
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}
const tx = async <T>(k: Kind, mode: IDBTransactionMode, f: (s: IDBObjectStore) => IDBRequest): Promise<T> => {
  const d = await idb();
  return new Promise((res, rej) => {
    const q = f(d.transaction(k, mode).objectStore(k));
    q.onsuccess = () => res(q.result as T);
    q.onerror = () => rej(q.error);
  });
};
const browser: Store = {
  where: "browser",
  list: (k) => tx<Row[]>(k, "readonly", (s) => s.getAll()),
  get: async (k, id) => (await tx<Row | undefined>(k, "readonly", (s) => s.get(id))) ?? null,
  put: async (k, row) => { await tx(k, "readwrite", (s) => s.put(row)); },
  del: async (k, id) => { await tx(k, "readwrite", (s) => s.delete(id)); },
};

let sharedP: Promise<Store | null> | null = null;
function sharedStore(): Promise<Store | null> {
  sharedP ??= (async () => {
    const db = await capability("db");
    if (!db) return null;
    const s: Store = {
      where: "shared",
      list: async (k) => {
        const snap = await db.collection(k).get();
        return snap.docs.map((d: { data: () => Row }) => ({ ...d.data() }));
      },
      get: async (k, id) => {
        const snap = await db.doc(`${k}/${id}`).get();
        return snap.exists ? { ...snap.data() } : null;
      },
      put: async (k, row) => { await db.doc(`${k}/${row.id}`).set(row); },
      del: async (k, id) => { await db.doc(`${k}/${id}`).delete(); },
    };
    return s;
  })();
  return sharedP;
}

/** Can this viewer save into the shared library? null: not told (try, and fall back on refusal). */
export async function canShare(): Promise<boolean | null> {
  const s = await sharedStore();
  if (!s) return false;
  const u = await capability("user");
  try { return u ? await u.can("data.write") : null; } catch { return null; }
}
export async function libraryWhere(): Promise<"shared" | "browser"> {
  return (await sharedStore()) ? "shared" : "browser";
}

/** Run a write on the shared library; if claude.ai refuses it, on this browser. */
async function write(f: (s: Store) => Promise<void>, prefer: Where = "shared"): Promise<Where> {
  const sh = prefer === "shared" ? await sharedStore() : null;
  if (sh && (await canShare()) !== false) {
    try { await f(sh); return "shared"; } catch { /* refused: keep it in this browser */ }
  }
  await f(browser);
  return "browser";
}
const storeOf = async (w?: Where): Promise<Store> => (w === "shared" ? ((await sharedStore()) ?? browser) : browser);

/* ------------------------------------------------------------------ bytes */
async function gzip(b: Uint8Array): Promise<Uint8Array> {
  if (typeof CompressionStream === "undefined") return b;
  const s = new Blob([b as BlobPart]).stream().pipeThrough(new CompressionStream("gzip"));
  return new Uint8Array(await new Response(s).arrayBuffer());
}
async function gunzip(b: Uint8Array): Promise<Uint8Array> {
  if (b[0] !== 0x1f || b[1] !== 0x8b || typeof DecompressionStream === "undefined") return b;
  const s = new Blob([b as BlobPart]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(s).arrayBuffer());
}
function b64(b: Uint8Array): string {
  let s = "";
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode(...b.subarray(i, i + 0x8000));
  return btoa(s);
}
function unb64(s: string): Uint8Array {
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
async function putBytes(s: Store, key: string, bytes: Uint8Array): Promise<number> {
  const t = b64(bytes);
  const n = Math.max(1, Math.ceil(t.length / CHUNK));
  for (let i = 0; i < n; i++) await s.put("tf_chunks", { id: `${key}_${i}`, data: t.slice(i * CHUNK, (i + 1) * CHUNK) });
  return n;
}
async function getBytes(s: Store, key: string, n: number): Promise<Uint8Array> {
  let t = "";
  for (let i = 0; i < n; i++) {
    const r = await s.get("tf_chunks", `${key}_${i}`);
    if (!r) throw new Error("Part of this file is missing from the library");
    t += String(r.data);
  }
  return unb64(t);
}
async function delBytes(s: Store, key: string, n: number) {
  for (let i = 0; i < n; i++) await s.del("tf_chunks", `${key}_${i}`).catch(() => undefined);
}

/* ------------------------------------------------------------------ API */
export async function listAll(): Promise<{ projects: Project[]; designs: Design[]; docs: Doc[] }> {
  const sh = await sharedStore();
  const out = { projects: [] as Project[], designs: [] as Design[], docs: [] as Doc[] };
  for (const [s, w] of [[sh, "shared"], [browser, "browser"]] as [Store | null, Where][]) {
    if (!s) continue;
    const [p, d, f] = await Promise.all([s.list("tf_projects"), s.list("tf_designs"), s.list("tf_docs")]).catch(() => [[], [], []]);
    out.projects.push(...(p as Project[]).map((x) => ({ ...x, where: w })));
    out.designs.push(...(d as Design[]).map((x) => ({ ...x, where: w })));
    out.docs.push(...(f as Doc[]).map((x) => ({ ...x, where: w })));
  }
  out.designs.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  out.projects.sort((a, b) => a.name.localeCompare(b.name));
  return out;
}

const clean = <T extends { where?: Where }>(x: T): Row => { const { where: _w, ...r } = x; return r as unknown as Row; };

export async function saveProject(p: Project): Promise<Where> {
  return write((s) => s.put("tf_projects", clean(p)), p.where ?? "shared");
}
export async function deleteProject(p: Project, designs: Design[]): Promise<void> {
  for (const d of designs.filter((x) => x.project_id === p.id)) await saveDesignMeta({ ...d, project_id: "" });
  await (await storeOf(p.where)).del("tf_projects", p.id);
}

/** Save a design with its whole result state (answers, options, chosen design), compressed. */
export async function saveDesign(meta: Design, state: unknown): Promise<Where> {
  const bytes = await gzip(new TextEncoder().encode(JSON.stringify(state)));
  return write(async (s) => {
    const old = meta.state_key ? await s.get("tf_designs", meta.id) : null;
    const key = `st${newId()}`;
    const n = await putBytes(s, key, bytes);
    await s.put("tf_designs", clean({ ...meta, state_key: key, state_n: n }));
    if (old?.state_key) await delBytes(s, String(old.state_key), Number(old.state_n) || 1);
  }, meta.where ?? "shared");
}
export async function saveDesignMeta(d: Design): Promise<void> {
  await (await storeOf(d.where)).put("tf_designs", clean(d));
}
export async function loadState<T>(d: Design): Promise<T> {
  const s = await storeOf(d.where);
  const bytes = await gunzip(await getBytes(s, d.state_key, d.state_n || 1));
  return JSON.parse(new TextDecoder().decode(bytes)) as T;
}
export async function deleteDesign(d: Design, docs: Doc[]): Promise<void> {
  const s = await storeOf(d.where);
  for (const f of docs.filter((x) => x.design_id === d.id)) await deleteDoc(f);
  await delBytes(s, d.state_key, d.state_n || 1);
  await s.del("tf_designs", d.id);
}

export async function addDoc(d: Design, file: Blob, name: string, kind: string): Promise<Doc> {
  if (file.size > MAX_FILE) throw new Error(`${name} is ${(file.size / 1048576).toFixed(1)} MB; the library takes files up to ${MAX_FILE / 1048576} MB`);
  const s = await storeOf(d.where);
  const key = `fl${newId()}`;
  const n = await putBytes(s, key, new Uint8Array(await file.arrayBuffer()));
  const doc: Doc = { id: newId(), design_id: d.id, name, kind, size: file.size, type: file.type || "application/octet-stream",
    created_at: now(), blob_key: key, blob_n: n, where: d.where };
  await s.put("tf_docs", clean(doc));
  return doc;
}
export async function getDoc(f: Doc): Promise<Blob> {
  const bytes = await getBytes(await storeOf(f.where), f.blob_key, f.blob_n);
  return new Blob([bytes as BlobPart], { type: f.type });
}
export async function deleteDoc(f: Doc): Promise<void> {
  const s = await storeOf(f.where);
  await delBytes(s, f.blob_key, f.blob_n);
  await s.del("tf_docs", f.id);
}

export function statusFrom(level: string | undefined, fails: number): Status {
  if (fails > 0 || level === "fail") return "checks_fail";
  if (level === "ready") return "ready";
  return level ? "open" : "draft";
}
