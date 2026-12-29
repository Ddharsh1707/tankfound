/* Client for the in-browser engine (hosted/engine-worker.js). Same operations as the HTTP API. */
type Pending = { resolve: (v: unknown) => void; reject: (e: Error) => void };

let worker: Worker | null = null;
let seq = 0;
const pending = new Map<number, Pending>();
const listeners = new Set<(msg: string) => void>();
let lastProgress = "Starting the calculation engine…";
const log: string[] = [];

function get(): Worker {
  if (worker) return worker;
  worker = new Worker(new URL("engine-worker.js", document.baseURI).href, { type: "module" });
  worker.onmessage = (e: MessageEvent) => {
    const d = e.data;
    if (d.progress !== undefined) {
      note(d.progress);
      if (/wasm instantiation failed|Failed to fetch|NetworkError/i.test(d.progress)) switchToMain("network blocked in worker");
      return;
    }
    const p = pending.get(d.id);
    if (!p) return;
    pending.delete(d.id);
    if (d.ok) p.resolve(d.result); else p.reject(new Error(d.error));
  };
  worker.onerror = (e) => {
    const msg = e.message || "the engine worker could not start (blocked or failed to load)";
    switchToMain(msg);
  };
  return worker;
}

export function onEngineProgress(f: (msg: string) => void): () => void {
  listeners.add(f); f(lastProgress);
  return () => { listeners.delete(f); };
}

/* ---- main-thread fallback: some hosts let a page, but not its worker, download Pyodide's WebAssembly ---- */
const PYODIDE = () => new URL("pyodide/", document.baseURI).href;   // Pyodide core served with the page
const SITE = "/home/pyodide/shipped";
let mode: "worker" | "main" = "worker";
let mainReady: Promise<void> | null = null;
let mpy: any = null; // eslint-disable-line @typescript-eslint/no-explicit-any
const queued: { op: string; input?: unknown; extra?: unknown; resolve: (v: unknown) => void; reject: (e: Error) => void }[] = [];

function note(msg: string) { log.push(msg); if (log.length > 8) log.shift(); lastProgress = log.join("\n"); listeners.forEach((l) => l(lastProgress)); }
const tick = () => new Promise((r) => setTimeout(r, 40)); // let the page paint before blocking work

function loadScript(src: string): Promise<void> {
  return new Promise((res, rej) => {
    const s = document.createElement("script");
    s.src = src; s.onload = () => res(); s.onerror = () => rej(new Error("could not load " + src));
    document.head.appendChild(s);
  });
}

async function bootMain(): Promise<void> {
  const t0 = Date.now();
  const p = (m: string) => note(`[${((Date.now() - t0) / 1000).toFixed(0)} s] ${m}`);
  p("Starting Python on the page's main thread…");
  // same standard-library handling as the worker (see hosted/engine-worker.js)
  const stdlib = ((await (await fetch(PYODIDE() + "python-stdlib.json")).json()) as { files: Record<string, string> }).files;
  const realFetch = window.fetch.bind(window);
  const empty = new Uint8Array([0x50, 0x4b, 0x05, 0x06, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
  window.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    return url.endsWith("python_stdlib.zip") ? Promise.resolve(new Response(empty.slice(0))) : realFetch(input, init);
  }) as typeof fetch;
  await loadScript(PYODIDE() + "pyodide.js");
  const w = window as unknown as { loadPyodide: (o: object) => Promise<any> }; // eslint-disable-line @typescript-eslint/no-explicit-any
  const lock = (await (await realFetch(PYODIDE() + "pyodide-lock.json")).json()) as { info: { python: string } };
  const lib = "/lib/python" + lock.info.python.split(".").slice(0, 2).join(".");
  mpy = await w.loadPyodide({
    indexURL: PYODIDE(),
    env: { HOME: "/home/pyodide", PYTHONPATH: lib },
    fsInit: (FS: { mkdirTree: (p: string) => void; writeFile: (p: string, d: Uint8Array) => void }) => {
      for (const [rel, b64] of Object.entries(stdlib)) {
        const full = lib + "/" + rel;
        FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
        const bin = atob(b64); const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        FS.writeFile(full, bytes);
      }
    },
  });
  p("Installing the tankfound engine…");
  const bundle = fetch(new URL("py-bundle.json", document.baseURI).href).then((r) => r.json());
  const { files } = (await bundle) as { files: Record<string, string> };
  for (const [rel, b64] of Object.entries(files)) {
    const full = SITE + "/" + rel;
    mpy.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
    const bin = atob(b64); const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    mpy.FS.writeFile(full, bytes);
  }
  mpy.runPython(`import sys; sys.path.insert(0, "${SITE}")`);
  mpy.runPython(await (await fetch(new URL("engine-bridge.py", document.baseURI).href)).text());
  p("ready");
}

async function mainCall(op: string, input?: unknown, extra?: unknown): Promise<unknown> {
  if (!mainReady) mainReady = bootMain().catch((e) => { mainReady = null; throw e; });
  await mainReady;
  await tick();
  if (["pdf", "xlsx", "dxf", "dxfzip", "sheetspdf", "calcpdf"].includes(op)) {
    const proxy = mpy.globals.get("report")(op, JSON.stringify(input));
    const bytes = proxy.toJs(); proxy.destroy();
    return bytes;
  }
  return JSON.parse(mpy.globals.get("call")(op, input ? JSON.stringify(input) : "", extra ? JSON.stringify(extra) : ""));
}

function switchToMain(reason: string) {
  if (mode === "main") return;
  mode = "main";
  note("Worker cannot load the runtime here (" + reason + "); using the main thread instead.");
  worker?.terminate(); worker = null;
  const again = [...pending.values()];
  pending.clear();
  // re-issue every call that was waiting on the worker
  for (const q of queued.splice(0)) mainCall(q.op, q.input, q.extra).then(q.resolve, q.reject);
  void again;
}

export function engineCall<T>(op: string, input?: unknown, extra?: unknown): Promise<T> {
  if (mode === "main") return mainCall(op, input, extra) as Promise<T>;
  const id = ++seq;
  return new Promise<T>((resolve, reject) => {
    const entry = { op, input, extra, resolve: resolve as (v: unknown) => void, reject };
    queued.push(entry);
    pending.set(id, {
      resolve: (v) => { queued.splice(queued.indexOf(entry), 1); entry.resolve(v); },
      reject: (e) => { queued.splice(queued.indexOf(entry), 1); entry.reject(e); },
    });
    get().postMessage({ id, op, input, extra });
  });
}

/* Platform capabilities of the hosted page (downloads, db). Each resolves to null when unavailable. */
type Use = (name: string) => Promise<any>; // eslint-disable-line @typescript-eslint/no-explicit-any
export function capability(name: string): Promise<any> { // eslint-disable-line @typescript-eslint/no-explicit-any
  const use = (window as unknown as { claude?: { use?: Use } }).claude?.use;
  return use ? use(name).catch(() => null) : Promise.resolve(null);
}
