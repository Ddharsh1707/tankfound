/* tankfound calculation engine in the browser.
 * Loads Pyodide (Python compiled to WebAssembly, served with the page) and the same tankfound Python
 * package that the server runs (pure Python: no numpy/scipy; pydantic replaced by hosted/pyshim), then answers {id, op, input, extra} messages with {id, ok, result} / {id, ok:false, error}.
 * Progress while loading is posted as {progress: "..."}.
 */
const PYODIDE = new URL("pyodide/", self.location.href).href;   // Pyodide core served with the page
const BUNDLE = "py-bundle.json?v=d045d9aa27";   // tankfound + reportlab + openpyxl sources, base64 per file
const SITE = "/home/pyodide/shipped";
// Pyodide asks for python_stdlib.zip; the host serves no .zip files, so the standard library ships as
// JSON (pyodide/python-stdlib.json) and is written into /lib/python3.X by the fsInit hook instead.
// Pyodide's own request is answered with an empty, valid zip so nothing else is fetched.
const EMPTY_ZIP = new Uint8Array([0x50, 0x4b, 0x05, 0x06, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
const realFetch = self.fetch.bind(self);
self.fetch = (input, init) => {
  const url = typeof input === "string" ? input : input instanceof URL ? input.href : String(input && input.url);
  if (url.endsWith("python_stdlib.zip")) return Promise.resolve(new Response(EMPTY_ZIP.slice(0)));
  return realFetch(input, init);
};
function b64bytes(b64) {
  const bin = atob(b64); const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}


let ready = null;
let py = null;

const t0 = Date.now();
function progress(msg) { self.postMessage({ progress: `[${((Date.now() - t0) / 1000).toFixed(0)} s] ${msg}` }); }
// forward the runtime's own warnings and errors to the page (the frame's console is not visible to the viewer)
for (const k of ["warn", "error"]) {
  const orig = console[k].bind(console);
  console[k] = (...a) => { orig(...a); progress(`${k}: ${a.map(String).join(" ").slice(0, 300)}`); };
}
self.addEventListener("unhandledrejection", (e) => progress("unhandled: " + String(e.reason).slice(0, 300)));
function withTimeout(p, ms, what) {
  return Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error(`${what} did not finish within ${ms / 1000} s`)), ms))]);
}

async function boot() {
  progress("Loading Python runtime…");
  progress("Loading the Python standard library…");
  const stdlib = (await (await realFetch(PYODIDE + "python-stdlib.json")).json()).files;
  progress("Starting Python (WebAssembly)…");
  const pyver = (await (await realFetch(PYODIDE + "pyodide-lock.json")).json()).info.python.split(".").slice(0, 2).join(".");
  const lib = "/lib/python" + pyver;
  const { loadPyodide } = await import("./pyodide/pyodide.mjs");   // imported after the fetch hook is set
  py = await withTimeout(loadPyodide({
    indexURL: PYODIDE, stdout: (t) => progress("py: " + t), stderr: (t) => progress("py err: " + t),
    env: { HOME: "/home/pyodide", PYTHONPATH: lib },
    // fsInit runs before Pyodide sets up its own paths, so the library folder comes from the lock file
    fsInit: (FS) => {
      for (const [rel, b64] of Object.entries(stdlib)) {
        const full = lib + "/" + rel;
        FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
        FS.writeFile(full, b64bytes(b64));
      }
    },
  }), 90000, "Starting Python");
  progress("Loading the engine files…");
  const bundleP = realFetch(new URL(BUNDLE, self.location.href).href).then((r) => {
    if (!r.ok) throw new Error("engine bundle: HTTP " + r.status);
    return r.json();
  });
  progress("Installing the tankfound engine…");
  const { files } = await bundleP;
  for (const [rel, b64] of Object.entries(files)) {
    const full = SITE + "/" + rel;
    py.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
    py.FS.writeFile(full, b64bytes(b64));
  }
  py.runPython(`import sys; sys.path.insert(0, "${SITE}")`);
  py.runPython(await (await realFetch(new URL("engine-bridge.py?v=90ceb9393f", self.location.href).href)).text());
  progress("ready");
}

self.onmessage = async (e) => {
  const { id, op, input, extra } = e.data;
  try {
    if (!ready) ready = boot().catch((err) => { ready = null; throw err; });
    await ready;
    if (op === "pdf" || op === "xlsx" || op === "dxf" || op === "dxfzip" || op === "sheetspdf" || op === "calcpdf") {
      const proxy = py.globals.get("report")(op, JSON.stringify(input));
      const bytes = proxy.toJs();
      proxy.destroy();
      self.postMessage({ id, ok: true, result: bytes }, [bytes.buffer]);
      return;
    }
    const out = py.globals.get("call")(op, input ? JSON.stringify(input) : "", extra ? JSON.stringify(extra) : "");
    self.postMessage({ id, ok: true, result: JSON.parse(out) });
  } catch (err) {
    self.postMessage({ id, ok: false, error: String(err && err.message ? err.message : err).split("\n").slice(-3).join(" ") });
  }
};
