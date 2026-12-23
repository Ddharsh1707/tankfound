// Build the hosted, server-free version into hosted/dist (relative paths, engine runs in the browser).
import { build } from "esbuild";
import { mkdirSync, copyFileSync, rmSync, cpSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";

const here = path.dirname(new URL(import.meta.url).pathname);
const root = path.resolve(here, "..");
const out = path.join(here, "dist");
const PY = process.env.PYTHON || "python3";   // e.g. PYTHON=python3.11 on AWS Amplify

// 1. Inputs, fetched fresh so the build is reproducible from the repository alone.
//    Pyodide core: npm package (pinned in package.json). Python: the engine wheel + pinned pure-Python wheels.
const PY_WHEELS = ["reportlab==5.0.1", "openpyxl==3.1.5", "et-xmlfile==2.0.0", "charset-normalizer==3.5.3", "pypdf==7.4.2"];
const pyDir = path.join(here, "py");
rmSync(pyDir, { recursive: true, force: true });
mkdirSync(pyDir, { recursive: true });
execSync(`${PY} -m pip wheel --no-deps -q -w ${pyDir} ${path.join(root, "..", "backend")}`, { stdio: "inherit" });
execSync(`${PY} -m pip download --no-deps -q --only-binary=:all: --platform any --implementation py ` +
  `--python-version 3.14 -d ${pyDir} ${PY_WHEELS.join(" ")}`, { stdio: "inherit" });
const pyodideSrc = path.join(root, "node_modules", "pyodide");
const pyodideDir = path.join(here, "pyodide");
rmSync(pyodideDir, { recursive: true, force: true });
mkdirSync(pyodideDir, { recursive: true });
for (const f of ["pyodide.js", "pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"])
  copyFileSync(path.join(pyodideSrc, f), path.join(pyodideDir, f));
rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
await build({
  entryPoints: [path.join(here, "main.tsx")],
  bundle: true, outfile: path.join(out, "app.js"), format: "iife", target: "es2020", jsx: "automatic",
  minify: false, sourcemap: false, logLevel: "info",
  alias: { "next/dynamic": path.join(here, "dynamic-shim.tsx"), "@": root },
  define: { "process.env.NEXT_PUBLIC_ENGINE": '"browser"', "process.env.NEXT_PUBLIC_API_URL": '""', "process.env.NODE_ENV": '"production"' },
});
execSync(`npx @tailwindcss/cli -i app/globals.css -o ${path.join(out, "app.css")}`, { cwd: root, stdio: "inherit" });
copyFileSync(path.join(here, "index.html"), path.join(out, "index.html"));
copyFileSync(path.join(here, "favicon.svg"), path.join(out, "favicon.svg"));
copyFileSync(path.join(here, "engine-worker.js"), path.join(out, "engine-worker.js"));
copyFileSync(path.join(here, "engine-bridge.py"), path.join(out, "engine-bridge.py"));
cpSync(path.join(here, "pyodide"), path.join(out, "pyodide"), { recursive: true,
  filter: (src) => !src.endsWith("python_stdlib.zip") });
execSync(`${PY} ${path.join(here, "make_stdlib_json.py")} ${path.join(here, "pyodide", "python_stdlib.zip")} ${path.join(out, "pyodide", "python-stdlib.json")}`, { stdio: "inherit" });
execSync(`${PY} ${path.join(here, "make_py_bundle.py")} ${path.join(out, "py-bundle.json")}`, { stdio: "inherit" });
console.log("hosted build ready:", out);
