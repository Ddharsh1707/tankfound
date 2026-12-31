"use client";
/* My designs: saved designs in project folders, as a list or a status board, each with its documents. */
import { useEffect, useMemo, useRef, useState } from "react";
import { download } from "@/lib/api";
import {
  DOC_KINDS, STATUSES, addDoc, deleteDesign, deleteDoc, deleteProject, getDoc, listAll, newId, now, saveDesignMeta,
  saveProject, canShare, libraryWhere,
  type Design, type Doc, type Project, type Status,
} from "@/lib/library";

const STATUS_UI: Record<Status, string> = {
  draft: "bg-paper text-steel", checks_fail: "bg-fail-bg text-fail", open: "bg-review-bg text-review",
  ready: "bg-pass-bg text-pass", issued: "bg-accent/10 text-accent", hold: "bg-nc-bg text-nc",
};
const stTitle = (s: Status) => STATUSES.find((x) => x.key === s)?.title ?? s;
const size = (b: number) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} kB`);
const day = (t: string) => new Date(t).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });

export default function Library({ onOpen, onClose, openingId }: { onOpen: (d: Design) => void; onClose: () => void; openingId: string | null }) {
  const [data, setData] = useState<{ projects: Project[]; designs: Design[]; docs: Doc[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [folder, setFolder] = useState<string>("all");
  const [q, setQ] = useState("");
  const [view, setView] = useState<"list" | "board">("list");
  const [docsFor, setDocsFor] = useState<Design | null>(null);
  const [where, setWhere] = useState<"shared" | "browser">("browser");
  const [can, setCan] = useState<boolean | null>(null);
  const reload = () => listAll().then(setData).catch((e) => setErr(String(e?.message ?? e)));
  useEffect(() => {
    reload();
    libraryWhere().then(setWhere);
    canShare().then(setCan);
    const t = setTimeout(() => setData((d) => d ?? { projects: [], designs: [], docs: [] }), 10000);
    return () => clearTimeout(t);
  }, []);

  const act = async (f: () => Promise<unknown>) => {
    setErr(null);
    try { await f(); await reload(); }
    catch (e) { setErr(`${(e as Error).message ?? e}. Saving into the shared library needs edit rights from the owner.`); }
  };
  const projects = data?.projects ?? [];
  const pname = (id: string) => projects.find((p) => p.id === id)?.name ?? "Unfiled";
  const shown = useMemo(() => (data?.designs ?? []).filter((d) =>
    (folder === "all" || (folder === "unfiled" ? !projects.some((p) => p.id === d.project_id) : d.project_id === folder))
    && (!q || `${d.tank_tag} ${d.title} ${d.city} ${d.method_name} ${pname(d.project_id)}`.toLowerCase().includes(q.toLowerCase()))),
  [data, folder, q]); // eslint-disable-line react-hooks/exhaustive-deps
  const docsOf = (d: Design) => (data?.docs ?? []).filter((f) => f.design_id === d.id);

  const newProject = () => {
    const name = prompt("Project name (for example the plant or the job number)");
    if (!name?.trim()) return;
    act(() => saveProject({ id: newId(), name: name.trim(), created_at: now() }));
  };
  const renameProject = (p: Project) => {
    const name = prompt("Rename the project", p.name);
    if (name?.trim()) act(() => saveProject({ ...p, name: name.trim() }));
  };
  const removeProject = (p: Project) => {
    if (confirm(`Delete the project "${p.name}"? Its designs are kept and move to Unfiled.`))
      act(() => deleteProject(p, data?.designs ?? [])).then(() => setFolder("all"));
  };
  const setStatus = (d: Design, s: Status) => act(() => saveDesignMeta({ ...d, status: s, status_manual: true, updated_at: now() }));
  const move = (d: Design, pid: string) => act(() => saveDesignMeta({ ...d, project_id: pid, updated_at: now() }));
  const rename = (d: Design) => {
    const t = prompt("Tank tag", d.tank_tag);
    if (t?.trim()) act(() => saveDesignMeta({ ...d, tank_tag: t.trim(), updated_at: now() }));
  };
  const remove = (d: Design) => {
    const n = docsOf(d).length;
    if (confirm(`Delete "${d.tank_tag || d.title}"${n ? ` and its ${n} document${n > 1 ? "s" : ""}` : ""}? This cannot be undone.`))
      act(() => deleteDesign(d, data?.docs ?? []));
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-xl font-semibold tracking-tight">My designs</h2>
        <span className="text-xs text-steel">
          {where === "shared" ? (can === false
            ? "Shared library: you can open everything; your own saves stay in this browser (saving here needs edit rights from the owner)."
            : "Shared library: everyone who opens this link sees these designs and their documents.")
            : "Saved in this browser."}
        </span>
        <button type="button" onClick={onClose} className="ml-auto rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium hover:bg-paper">← Back to the design</button>
      </div>
      {err && <div className="rounded-lg border border-fail/30 bg-fail-bg px-4 py-3 text-sm text-fail">{err}</div>}

      <div className="grid gap-4 lg:grid-cols-[220px_1fr]">
        <aside className="rounded-2xl border border-line bg-white p-3 shadow-sm">
          <div className="mb-2 flex items-center justify-between px-2 text-xs font-semibold uppercase tracking-wide text-steel">
            Projects <button type="button" onClick={newProject} className="rounded px-2 py-0.5 text-accent hover:bg-paper">+ New</button>
          </div>
          {[{ id: "all", name: "All designs" }, ...projects, { id: "unfiled", name: "Unfiled" }].map((p) => {
            const n = p.id === "all" ? data?.designs.length ?? 0 : p.id === "unfiled"
              ? (data?.designs ?? []).filter((d) => !projects.some((x) => x.id === d.project_id)).length
              : (data?.designs ?? []).filter((d) => d.project_id === p.id).length;
            const real = projects.find((x) => x.id === p.id);
            return (
              <div key={p.id} className={`group flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm ${folder === p.id ? "bg-accent/10 font-medium text-accent" : "hover:bg-paper"}`}>
                <button type="button" onClick={() => setFolder(p.id)} className="flex-1 truncate text-left">{real ? "📁 " : ""}{p.name}</button>
                <span className="text-xs text-steel">{n}</span>
                {real && <span className="hidden gap-1 group-hover:flex">
                  <button type="button" title="Rename" onClick={() => renameProject(real)} className="text-xs text-steel hover:text-ink">✎</button>
                  <button type="button" title="Delete project" onClick={() => removeProject(real)} className="text-xs text-steel hover:text-fail">✕</button>
                </span>}
              </div>
            );
          })}
        </aside>

        <section className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search tank tag, city, method, project…"
              className="min-w-[240px] flex-1 rounded-lg border border-line bg-white px-3 py-2 text-sm" />
            <div className="flex rounded-lg border border-line bg-white p-0.5 text-sm">
              {(["list", "board"] as const).map((v) => (
                <button key={v} type="button" onClick={() => setView(v)}
                  className={`rounded-md px-3 py-1.5 ${view === v ? "bg-accent text-white" : "text-steel hover:text-ink"}`}>{v === "list" ? "List" : "Status board"}</button>
              ))}
            </div>
          </div>

          {!data && <p className="text-sm text-steel">Loading the library…</p>}
          {data && shown.length === 0 && (
            <div className="rounded-2xl border border-dashed border-line bg-white p-8 text-center text-sm text-steel">
              No saved designs here yet. Finish a design and press <b>Save design</b> on its result page.
            </div>
          )}

          {data && shown.length > 0 && view === "list" && (
            <div className="overflow-x-auto rounded-2xl border border-line bg-white shadow-sm">
              <table className="w-full text-sm">
                <thead className="bg-paper text-left text-xs uppercase tracking-wide text-steel">
                  <tr><th className="px-4 py-2">Tank</th><th className="px-3 py-2">Project</th><th className="px-3 py-2">Status</th>
                    <th className="px-3 py-2">Checks</th><th className="px-3 py-2">Documents</th><th className="px-3 py-2">Saved</th><th className="px-3 py-2" /></tr>
                </thead>
                <tbody>{shown.map((d) => (
                  <tr key={`${d.where}-${d.id}`} className="border-t border-line align-top">
                    <td className="min-w-[280px] max-w-[360px] px-4 py-3">
                      <button type="button" onClick={() => onOpen(d)} className="text-left font-semibold text-accent hover:underline">
                        {openingId === d.id ? "Opening…" : d.tank_tag || "Untitled tank"}</button>
                      <div className="line-clamp-2 text-xs text-steel" title={d.method_name}>{d.method_name}{d.D ? ` · D ${d.D} m` : ""}{d.city ? ` · ${d.city}` : ""}</div>
                      {d.note && <div className="mt-0.5 text-xs text-steel">{d.note}</div>}
                      {d.where === "browser" && <div className="mt-0.5 text-[11px] text-nc">in this browser only</div>}
                    </td>
                    <td className="px-3 py-3">
                      <select value={projects.some((p) => p.id === d.project_id) ? d.project_id : ""} onChange={(e) => move(d, e.target.value)}
                        className="rounded border border-line bg-white px-2 py-1 text-xs">
                        <option value="">Unfiled</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                      </select>
                    </td>
                    <td className="px-3 py-3">
                      <select value={d.status} onChange={(e) => setStatus(d, e.target.value as Status)}
                        className={`rounded px-2 py-1 text-xs font-medium ${STATUS_UI[d.status]}`}>
                        {STATUSES.map((s) => <option key={s.key} value={s.key}>{s.title}</option>)}
                      </select>
                    </td>
                    <td className="num px-3 py-3 text-xs"><span className="text-pass">{d.pass} pass</span>{d.fail ? <span className="text-fail"> · {d.fail} fail</span> : null}</td>
                    <td className="px-3 py-3"><button type="button" onClick={() => setDocsFor(d)} className="text-xs text-accent hover:underline">{docsOf(d).length} file{docsOf(d).length === 1 ? "" : "s"} · open</button></td>
                    <td className="px-3 py-3 text-xs text-steel">{day(d.updated_at)}</td>
                    <td className="px-3 py-3 text-right whitespace-nowrap">
                      <button type="button" onClick={() => onOpen(d)} className="rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#163d6c]">Open result</button>
                      <button type="button" onClick={() => rename(d)} className="ml-1 rounded px-2 py-1 text-xs text-steel hover:bg-paper">Rename</button>
                      <button type="button" onClick={() => remove(d)} className="rounded px-2 py-1 text-xs text-steel hover:bg-fail-bg hover:text-fail">Delete</button>
                    </td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}

          {data && shown.length > 0 && view === "board" && (
            <div className="flex gap-3 overflow-x-auto pb-2">
              {STATUSES.map((s) => (
                <div key={s.key} className="w-[220px] shrink-0 rounded-2xl border border-line bg-paper/60 p-2"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => { const id = e.dataTransfer.getData("text/plain"); const d = shown.find((x) => `${x.where}-${x.id}` === id); if (d && d.status !== s.key) setStatus(d, s.key); }}>
                  <div className={`mb-2 rounded-lg px-2 py-1 text-xs font-semibold ${STATUS_UI[s.key]}`}>{s.title} · {shown.filter((d) => d.status === s.key).length}</div>
                  <div className="space-y-2">
                    {shown.filter((d) => d.status === s.key).map((d) => (
                      <div key={`${d.where}-${d.id}`} draggable onDragStart={(e) => e.dataTransfer.setData("text/plain", `${d.where}-${d.id}`)}
                        className="cursor-grab rounded-xl border border-line bg-white p-3 text-sm shadow-sm">
                        <button type="button" onClick={() => onOpen(d)} className="text-left font-semibold text-accent hover:underline">{openingId === d.id ? "Opening…" : d.tank_tag || "Untitled tank"}</button>
                        <div className="text-xs text-steel">{pname(d.project_id)}</div>
                        <div className="mt-1 line-clamp-2 text-xs text-steel" title={d.method_name}>{d.method_name}</div>
                        <div className="num mt-1 text-xs"><span className="text-pass">{d.pass} pass</span>{d.fail ? <span className="text-fail"> · {d.fail} fail</span> : null}</div>
                        <div className="mt-2 flex items-center gap-2">
                          <button type="button" onClick={() => setDocsFor(d)} className="text-xs text-accent hover:underline">{docsOf(d).length} doc{docsOf(d).length === 1 ? "" : "s"}</button>
                          <select value={d.status} onChange={(e) => setStatus(d, e.target.value as Status)} className="ml-auto rounded border border-line px-1 py-0.5 text-[11px]">
                            {STATUSES.map((x) => <option key={x.key} value={x.key}>{x.title}</option>)}
                          </select>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {docsFor && <DocsPanel d={docsFor} docs={docsOf(docsFor)} onClose={() => setDocsFor(null)} onChanged={reload} />}
    </div>
  );
}

function DocsPanel({ d, docs, onClose, onChanged }: { d: Design; docs: Doc[]; onClose: () => void; onChanged: () => Promise<void> }) {
  const [kind, setKind] = useState(DOC_KINDS[0]);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const upload = async (fs: FileList | null) => {
    if (!fs?.length) return;
    setErr(null);
    for (const f of Array.from(fs)) {
      setBusy(`Saving ${f.name}…`);
      try { await addDoc(d, f, f.name, kind); }
      catch (e) { setErr(`${f.name}: ${(e as Error).message}${d.where === "shared" ? ". Adding to the shared library needs edit rights from the owner." : ""}`); }
    }
    setBusy(null); if (file.current) file.current.value = "";
    await onChanged();
  };
  const get = async (f: Doc) => {
    setErr(null); setBusy(`Preparing ${f.name}…`);
    try { await download(await getDoc(f), f.name); } catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  };
  const del = async (f: Doc) => {
    if (!confirm(`Delete ${f.name}? This cannot be undone.`)) return;
    try { await deleteDoc(f); await onChanged(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/30" onClick={onClose}>
      <div className="h-full w-full max-w-lg overflow-y-auto bg-white p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start gap-3">
          <div><div className="text-xs uppercase tracking-wide text-steel">Saved documents</div>
            <h3 className="text-lg font-semibold">{d.tank_tag || "Untitled tank"}</h3>
            <div className="text-xs text-steel">{d.method_name}</div></div>
          <button type="button" onClick={onClose} className="ml-auto rounded px-2 py-1 text-steel hover:bg-paper">✕</button>
        </div>
        <div className="mt-4 rounded-xl border border-line p-3">
          <div className="text-sm font-medium">Add documents</div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <select value={kind} onChange={(e) => setKind(e.target.value)} className="rounded border border-line px-2 py-1.5 text-sm">
              {DOC_KINDS.map((k) => <option key={k}>{k}</option>)}
            </select>
            <input ref={file} type="file" multiple onChange={(e) => upload(e.target.files)} className="text-sm" />
          </div>
          <p className="mt-2 text-xs text-steel">Soil report, vendor GA, issued calculation, drawings: up to 15 MB each.
            {d.where === "shared" ? " Everyone who opens this link can open them." : " Kept in this browser."}</p>
        </div>
        {busy && <p className="mt-3 text-sm text-steel">{busy}</p>}
        {err && <p className="mt-3 rounded-lg bg-fail-bg px-3 py-2 text-sm text-fail">{err}</p>}
        <div className="mt-4 space-y-2">
          {docs.length === 0 && <p className="text-sm text-steel">No documents yet.</p>}
          {DOC_KINDS.filter((k) => docs.some((f) => f.kind === k)).map((k) => (
            <div key={k}>
              <div className="mt-3 text-xs font-semibold uppercase tracking-wide text-steel">{k}</div>
              {docs.filter((f) => f.kind === k).sort((a, b) => b.created_at.localeCompare(a.created_at)).map((f) => (
                <div key={f.id} className="mt-1 flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-sm">
                  <div className="min-w-0 flex-1"><div className="truncate font-medium">{f.name}</div>
                    <div className="text-xs text-steel">{size(f.size)} · {day(f.created_at)}</div></div>
                  <button type="button" onClick={() => get(f)} className="rounded-lg border border-line px-3 py-1 text-xs hover:bg-paper">Download</button>
                  <button type="button" onClick={() => del(f)} className="rounded px-2 py-1 text-xs text-steel hover:text-fail">Delete</button>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
