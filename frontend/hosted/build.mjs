// Build the hosted, server-free version into hosted/dist (relative paths, engine runs in the browser).
import { build } from "esbuild";
import { mkdirSync, copyFileSync, rmSync, cpSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";

const here = path.dirname(new URL(import.meta.url).pathname);
const root = path.resolve(here, "..");
const out = path.join(here, "dist");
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
copyFileSync(path.join(here, "engine-worker.js"), path.join(out, "engine-worker.js"));
copyFileSync(path.join(here, "engine-bridge.py"), path.join(out, "engine-bridge.py"));
cpSync(path.join(here, "pyodide"), path.join(out, "pyodide"), { recursive: true,
  filter: (src) => !src.endsWith("python_stdlib.zip") });
execSync(`python3 ${path.join(here, "make_stdlib_json.py")} ${path.join(here, "pyodide", "python_stdlib.zip")} ${path.join(out, "pyodide", "python-stdlib.json")}`, { stdio: "inherit" });
execSync(`python3 ${path.join(here, "make_py_bundle.py")} ${path.join(out, "py-bundle.json")}`, { stdio: "inherit" });
console.log("hosted build ready:", out);
