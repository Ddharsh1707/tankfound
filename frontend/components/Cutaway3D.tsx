"use client";
import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { Line, OrbitControls } from "@react-three/drei";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { Check, Geometry, Ring } from "@/lib/types";
import { failingParts } from "@/lib/checkParts";

/* ------------------------------------------------------------------ colours: one per part */
export const SOIL_COL: Record<string, { c: string; label: string }> = {
  fill: { c: "#a07850", label: "Topsoil / fill" },
  clay: { c: "#c8763a", label: "Clay" },
  "soft clay": { c: "#9b5a8a", label: "Soft / compressible clay" },
  sand: { c: "#e6c35c", label: "Sand" },
  gravel: { c: "#9aa3ab", label: "Gravel" },
  rock: { c: "#6c6f86", label: "Rock" },
  deeper: { c: "#c9b79c", label: "Soil (from soil data)" },
};
const PART_COL: Record<string, string> = {
  ringwall: "#4f86e8", footing: "#12a59a", raft: "#8b6cf0", PCC: "#5f6670", "tank pad fill": "#f4cf5d",
  "soil over outer projection": "#b48a5c", "soil over inner projection": "#b48a5c",
};
const COL = {
  shellA: "#2f6fb5", shellB: "#3d82c9", roof: "#24588f", bottom: "#1f2a37", liquid: "#4fb0ff",
  anchor: "#f5b301", plate: "#a16207", pile: "#64748b", hoop: "#e11d48", vert: "#f97316", ftgBar: "#d946ef",
  raftBot: "#dc2626", raftTop: "#16a34a", improved: "#2fb36b", gwt: "#1e7ae6", dim: "#0b3d7a", pick: "#fde047",
};

type Info = { title: string; rows: [string, string][] };
const fmtN = (x: number) => (Math.abs(x) >= 100 ? x.toFixed(0) : Math.abs(x) >= 10 ? x.toFixed(1) : x.toFixed(2));
type PartDef = { id: string; label: string; color: string; group: "Tank" | "Foundation" | "Reinforcement" | "Ground"; info: Info };

const CUT = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0);
const f2 = (x: number) => x.toFixed(2);
const vol = (r: Ring) => Math.PI * (r.r_out ** 2 - r.r_in ** 2) * (r.y1 - r.y0);

/* ------------------------------------------------------------------ primitives */
function Ringed({ r_in, r_out, y0, y1, color, opacity = 1, cut, seg = 128, z = 0.03, onPick, picked, hover }: {
  r_in: number; r_out: number; y0: number; y1: number; color: string; opacity?: number; cut: boolean; seg?: number; z?: number;
  onPick?: () => void; picked?: boolean; hover?: (on: boolean) => void;
}) {
  const geo = useMemo(() => new THREE.LatheGeometry([new THREE.Vector2(r_in, y0), new THREE.Vector2(r_out, y0),
    new THREE.Vector2(r_out, y1), new THREE.Vector2(r_in, y1), new THREE.Vector2(r_in, y0)], seg), [r_in, r_out, y0, y1, seg]);
  const tr = opacity < 1;
  const cutCol = useMemo(() => new THREE.Color(color).multiplyScalar(0.82).getStyle(), [color]);
  const em = picked ? COL.pick : "#000000";
  const ev = onPick ? {
    onClick: (e: ThreeEvent<MouseEvent>) => { e.stopPropagation(); onPick(); },
    onPointerOver: (e: ThreeEvent<PointerEvent>) => { e.stopPropagation(); hover?.(true); },
    onPointerOut: () => hover?.(false),
  } : {};
  return (
    <group>
      <mesh geometry={geo} castShadow receiveShadow {...ev}>
        <meshStandardMaterial color={color} roughness={0.8} side={THREE.DoubleSide} transparent={tr} opacity={opacity}
          depthWrite={!tr} emissive={em} emissiveIntensity={picked ? 0.35 : 0} clippingPlanes={cut ? [CUT] : []} />
      </mesh>
      {cut && [1, -1].map((s) => (
        <mesh key={s} position={[s * (r_in + r_out) / 2, (y0 + y1) / 2, z]} {...ev}>
          <planeGeometry args={[Math.max(r_out - r_in, 0.001), Math.max(y1 - y0, 0.001)]} />
          <meshStandardMaterial color={cutCol} roughness={0.95} side={THREE.DoubleSide} transparent={tr}
            opacity={tr ? Math.min(1, opacity * 1.4) : 1} depthWrite={!tr} emissive={em} emissiveIntensity={picked ? 0.35 : 0} />
        </mesh>
      ))}
    </group>
  );
}

/** Instanced bars: [x, y, z, length, axis, angle]; axis 0 vertical, 1 along x, 2 along z, 3 radial at angle. */
function Bars({ items, dia, color, cut, onPick }: { items: number[][]; dia: number; color: string; cut: boolean; onPick?: () => void }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  useEffect(() => {
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3();
    const up = new THREE.Vector3(0, 1, 0);
    items.forEach(([x, y, z, len, axis, ang], i) => {
      let dir = up;
      if (axis === 1) dir = new THREE.Vector3(1, 0, 0);
      else if (axis === 2) dir = new THREE.Vector3(0, 0, 1);
      else if (axis === 3) dir = new THREE.Vector3(Math.cos(ang), 0, Math.sin(ang));
      q.setFromUnitVectors(up, dir);
      s.set(1, len, 1); p.set(x, y, z);
      m.compose(p, q, s);
      ref.current?.setMatrixAt(i, m);
    });
    if (ref.current) ref.current.instanceMatrix.needsUpdate = true;
  }, [items]);
  if (!items.length) return null;
  return (
    <instancedMesh key={items.length} ref={ref} args={[undefined, undefined, items.length]}
      onClick={onPick ? (e) => { e.stopPropagation(); onPick(); } : undefined}>
      <cylinderGeometry args={[dia / 2, dia / 2, 1, 8]} />
      <meshStandardMaterial color={color} metalness={0.35} roughness={0.45} clippingPlanes={cut ? [CUT] : []} />
    </instancedMesh>
  );
}

function Hoop({ r, y, dia, color, cut, onPick }: { r: number; y: number; dia: number; color: string; cut: boolean; onPick?: () => void }) {
  return (
    <mesh position={[0, y, 0]} rotation={[Math.PI / 2, 0, 0]} onClick={onPick ? (e) => { e.stopPropagation(); onPick(); } : undefined}>
      <torusGeometry args={[r, Math.max(dia / 2, 0.006), 6, 220]} />
      <meshStandardMaterial color={color} metalness={0.35} roughness={0.45} clippingPlanes={cut ? [CUT] : []} />
    </mesh>
  );
}

function Shell({ r, y0, y1, color, cut, onPick, picked }: { r: number; y0: number; y1: number; color: string; cut: boolean; onPick: () => void; picked: boolean }) {
  const geo = useMemo(() => new THREE.LatheGeometry([new THREE.Vector2(r, y0), new THREE.Vector2(r, y1)], 160), [r, y0, y1]);
  return (
    <mesh geometry={geo} onClick={(e) => { e.stopPropagation(); onPick(); }}>
      <meshStandardMaterial color={color} side={THREE.DoubleSide} roughness={0.45} metalness={0.4}
        emissive={picked ? COL.pick : "#000"} emissiveIntensity={picked ? 0.3 : 0} clippingPlanes={cut ? [CUT] : []} />
    </mesh>
  );
}

function Roof({ r, y, rise, cut }: { r: number; y: number; rise: number; cut: boolean }) {
  const geo = useMemo(() => {
    const pts: THREE.Vector2[] = [];
    for (let i = 0; i <= 24; i++) { const x = r * (1 - i / 24); pts.push(new THREE.Vector2(x, y + rise * (1 - x / r))); }
    return new THREE.LatheGeometry(pts, 128);
  }, [r, y, rise]);
  return <mesh geometry={geo}><meshStandardMaterial color={COL.roof} side={THREE.DoubleSide} roughness={0.5} metalness={0.35} clippingPlanes={cut ? [CUT] : []} /></mesh>;
}

/* ------------------------------------------------------------------ labels */
type Label = { key: string; text: string; at: [number, number, number]; kind: "dim" | "soil" | "gwt" | "imp" | "level" | "part" | "note" | "mark"; color?: string; hi?: boolean };

export const MCATS = [["tank", "Tank"], ["foundation", "Foundation"], ["anchors", "Anchors"], ["rebar", "Reinforcement"], ["ground", "Ground"], ["levels", "Levels"]] as const;
const CAT_COL: Record<string, string> = { tank: "#2f6fb5", foundation: "#0b3d7a", anchors: "#a16207", rebar: "#e11d48", ground: "#14733f", levels: "#b45309" };
const VIEW_CATS: Record<string, string[]> = { "3d": ["tank", "levels"], section: ["tank", "foundation", "ground", "levels"], detail: ["foundation"],
  rebar: ["rebar", "anchors"], top: ["foundation"], anchor: ["anchors", "rebar"], ground: ["ground", "levels"] };
function Labels({ labels, refs }: { labels: Label[]; refs: React.RefObject<(HTMLDivElement | null)[]> }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    labels.forEach((l, i) => {
      const el = refs.current?.[i];
      if (!el) return;
      v.set(...l.at).project(camera);
      el.style.display = v.z > 1 || v.z < -1 ? "none" : "block";
      el.style.transform = `translate(${l.kind === "mark" ? "-100%" : "-50%"}, -50%) translate(${((v.x + 1) / 2) * size.width}px, ${((1 - v.y) / 2) * size.height}px)`;
    });
  });
  return null;
}

type View = "3d" | "section" | "detail" | "rebar" | "top" | "anchor" | "ground";
function Camera({ view, g, nonce }: { view: View; g: Geometry; nonce: number }) {
  const { camera, controls, gl } = useThree();
  useEffect(() => { gl.localClippingEnabled = true; }, [gl]);
  useEffect(() => {
    const c = controls as unknown as OrbitControlsImpl | null;
    const R = g.shell?.r ?? 12, H = g.roof?.y_base ?? 15;
    const f = g.rings.find((r) => r.name === "ringwall") ?? g.rings.find((r) => r.name === "raft") ?? g.rings[0];
    let pos: number[], tgt: number[];
    if (view === "section") { pos = [0, H * 0.2, R * 3.6]; tgt = [0, H * 0.15, 0]; }
    else if (view === "anchor" && g.anchors?.n) {
      const rb = g.anchors.radius ?? R, yt = g.levels?.["top of ringwall"] ?? 1;
      pos = [rb + 0.9, yt + 0.4, 2.0]; tgt = [rb, yt - 0.25, 0];
    } else if (view === "ground") {
      const im = g.ground?.improved; const yb = im ? im.y0 : Math.min(...(g.ground?.layers ?? []).map((l) => l.y0), -5);
      const ext = g.ground?.extent_r ?? R * 1.6;
      pos = [0, (yb + 2) / 2, ext * 2.2]; tgt = [0, yb / 2, 0];
    }
    else if (view === "top") { pos = [0, R * 5, 0.01]; tgt = [0, 0, 0]; }
    else if (view === "detail" || view === "rebar") {
      const ys = g.rings.map((r) => r.y0);
      const x = f ? (f.name === "raft" ? f.r_out - 1.5 : (f.r_in + f.r_out) / 2) : R;
      const y = (Math.min(...ys, 0) + (g.levels?.["top of ringwall"] ?? 0.5)) / 2;
      pos = view === "rebar" ? [x + 2.2, y + 1.6, 5.2] : [x + 1.5, y + 1.5, 8]; tgt = [x, y, 0];
    } else { pos = [R * 2.6, H * 1.25, R * 2.6]; tgt = [0, H * 0.2, 0]; }
    camera.position.set(pos[0], pos[1], pos[2]);
    if (c) { c.target.set(tgt[0], tgt[1], tgt[2]); c.update(); } else camera.lookAt(tgt[0], tgt[1], tgt[2]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, nonce, controls]);
  return null;
}

/* ------------------------------------------------------------------ the model */
export default function Cutaway3D({ g, height = 680, checks, focus }: { g: Geometry; height?: number; checks?: Check[]; focus?: { ids: string[]; title: string; n: number } | null }) {
  const [view, setView] = useState<View>("3d");
  const [nonce, setNonce] = useState(0);
  const [cut, setCut] = useState(true);
  const [xray, setXray] = useState(false);
  const [cats, setCats] = useState<string[]>(VIEW_CATS["3d"]);
  const [hiDim, setHiDim] = useState<string | null>(null);
  const [panel, setPanel] = useState<"parts" | "measure">("parts");
  const showDims = cats.length > 0;
  const [hidden, setHidden] = useState<Record<string, boolean>>({});
  const [pick, setPick] = useState<string | null>(null);
  const [hov, setHov] = useState<string | null>(null);
  const fails = useMemo(() => failingParts(checks, g), [checks, g]);
  const nFail = Object.keys(fails).length;
  const [showFail, setShowFail] = useState(true);
  const [focusIds, setFocusIds] = useState<string[]>([]);
  useEffect(() => {
    if (!focus) return;
    const ids = focus.ids.filter((id) => !id.startsWith("soil:") || focus.ids.length === 1);
    setFocusIds(focus.ids);
    setPick(ids[0] ?? null);
    setHidden({});
    const v: View = focus.ids.some((i) => ["hoops", "vert", "ftg", "raftB", "raftT"].includes(i)) ? "rebar"
      : focus.ids.includes("anchors") && g.anchors?.n ? "anchor"
      : focus.ids.some((i) => i.startsWith("ring:") || i === "bottom") ? "detail" : "ground";
    setView(v); setNonce((n) => n + 1); setCats(VIEW_CATS[v] ?? []); setCut(true); setXray(v === "rebar" || v === "anchor");
  }, [focus, g.anchors?.n]);
  const RED = "#dc2626";
  /** colour of a part: red when a check on it fails (and failures are shown), yellow when focused from a check */
  const tint = (id: string, base: string) => (showFail && fails[id] ? (id.startsWith("soil:") ? "#f0a3a3" : RED) : focusIds.includes(id) ? COL.pick : base);
  const refs = useRef<(HTMLDivElement | null)[]>([]);
  const go = (v: View) => {
    setView(v); setNonce((n) => n + 1); setCats(VIEW_CATS[v] ?? []);
    if (v !== "top") setCut(true);
    setXray(v === "rebar" || v === "anchor");
  };

  const ground = g.ground;
  const soilR = ground?.extent_r ?? 20;
  const rb = useMemo(() => g.rebar ?? {}, [g.rebar]);

  const parts = useMemo(() => {
    const P: PartDef[] = [];
    if (g.shell?.courses.length) {
      const cs = g.shell.courses;
      P.push({ id: "shell", label: `Tank shell (${cs.length} courses)`, color: COL.shellA, group: "Tank", info: { title: "Tank shell", rows: [
        ["Diameter", `${f2(2 * g.shell.r)} m`], ["Height", `${f2(cs[cs.length - 1].y1 - cs[0].y0)} m`],
        ...cs.map((c) => [`Course ${c.n}`, `${f2(c.y1 - c.y0)} m high, ${c.t_mm} mm`] as [string, string])] } });
    }
    if (g.bottom_plate) P.push({ id: "bottom", label: "Bottom plate", color: COL.bottom, group: "Tank", info: { title: "Bottom plate", rows: [["Diameter", `${f2(2 * g.bottom_plate.r)} m`], ["Thickness", `${(g.bottom_plate.t * 1000).toFixed(0)} mm`]] } });
    if (g.liquid) P.push({ id: "liquid", label: "Liquid (operating level)", color: COL.liquid, group: "Tank", info: { title: "Liquid", rows: [["Height", `${f2(g.liquid.y1 - g.liquid.y0)} m`]] } });
    if (g.roof && g.roof.type !== "floating") P.push({ id: "roof", label: `Roof (${g.roof.type})`, color: COL.roof, group: "Tank", info: { title: "Roof", rows: [["Rise", `${f2(g.roof.rise)} m`]] } });
    [...g.rings, ...(g.pad ? [g.pad] : [])].forEach((r) => {
      const id = `ring:${r.name}`;
      const color = PART_COL[r.name] ?? (r.kind === "pcc" ? PART_COL.PCC : r.kind === "fill" ? "#b48a5c" : "#9aa4b2");
      const rows: [string, string][] = r.r_in > 0.01
        ? [["Inner diameter", `${f2(2 * r.r_in)} m`], ["Outer diameter", `${f2(2 * r.r_out)} m`], ["Width", `${f2(r.r_out - r.r_in)} m`]]
        : [["Diameter", `${f2(2 * r.r_out)} m`]];
      rows.push(["Thickness / height", `${f2(r.y1 - r.y0)} m`], ["Top level", `${r.y1 >= 0 ? "+" : ""}${f2(r.y1)} m`], ["Bottom level", `${f2(r.y0)} m`],
        ["Volume", `${vol(r).toFixed(1)} m³`], ["Material", r.kind === "concrete" ? "Reinforced concrete" : r.kind === "pcc" ? "Plain concrete (PCC)" : "Compacted fill"]);
      const name = r.name[0].toUpperCase() + r.name.slice(1);
      P.push({ id, label: name, color, group: "Foundation", info: { title: name, rows } });
    });
    if (g.anchors?.n) P.push({ id: "anchors", label: g.anchors.label ?? `Anchor bolts (${g.anchors.n})`, color: COL.anchor, group: "Foundation", info: { title: "Anchor bolts", rows: [
      ["Number", `${g.anchors.n}`], ["Diameter", `${((g.anchors.dia ?? 0) * 1000).toFixed(0)} mm`], ["Bolt circle", `${f2(2 * (g.anchors.radius ?? 0))} m`],
      ["Embedment", `${(((g.anchors.y_top ?? 0) - 0.3 - (g.anchors.y_bottom ?? 0)) * 1000).toFixed(0)} mm`],
      ...(g.anchors.plate ? [["Head plate", `${(g.anchors.plate * 1000).toFixed(0)} mm square`] as [string, string]] : [])] } });
    if (g.piles?.n) P.push({ id: "piles", label: `Piles (${g.piles.n})`, color: COL.pile, group: "Foundation", info: { title: "Piles", rows: [["Number", `${g.piles.n}`], ["Diameter", `${f2(g.piles.dia)} m`], ["Length", `${f2(g.piles.y_top - g.piles.y_bottom)} m`]] } });
    if (rb.hoops?.length) P.push({ id: "hoops", label: rb.hoop_label ?? "Hoop bars", color: COL.hoop, group: "Reinforcement", info: { title: "Ringwall hoop bars", rows: [["Bars", rb.hoop_label ?? ""], ["Purpose", "ring tension from the fill and liquid inside"]] } });
    if (rb.vertical) P.push({ id: "vert", label: `Vertical bars ${rb.vertical.label ?? ""}`, color: COL.vert, group: "Reinforcement", info: { title: "Ringwall vertical bars", rows: [["Bars", rb.vertical.label ?? ""], ["Count", rb.vertical.faces.map((f) => f.count).join(" + ")]] } });
    if (rb.footing_radial) P.push({ id: "ftg", label: `Footing bars ${rb.footing_radial.label}`, color: COL.ftgBar, group: "Reinforcement", info: { title: "Footing bottom bars", rows: [["Bars", rb.footing_radial.label], ["Count", `${rb.footing_radial.count}`], ["Purpose", "footing cantilever bending"]] } });
    if (rb.raft_bottom) P.push({ id: "raftB", label: `Raft bottom mesh ${rb.raft_bottom.label}`, color: COL.raftBot, group: "Reinforcement", info: { title: "Raft bottom mesh", rows: [["Bars", rb.raft_bottom.label], ["Bars each way", `${rb.raft_bottom.bars.length}`]] } });
    if (rb.raft_top) P.push({ id: "raftT", label: `Raft top mesh ${rb.raft_top.label}`, color: COL.raftTop, group: "Reinforcement", info: { title: "Raft top mesh", rows: [["Bars", rb.raft_top.label], ["Bars each way", `${rb.raft_top.bars.length}`]] } });
    if (ground) {
      ground.layers.forEach((l, i) => {
        const sc = SOIL_COL[l.kind ?? "deeper"] ?? SOIL_COL.deeper;
        P.push({ id: `soil:${i}`, label: l.name, color: sc.c, group: "Ground", info: { title: l.name, rows: [
          ["From", `${f2(l.y1)} m`], ["To", `${f2(l.y0)} m`], ["Thickness", `${f2(l.y1 - l.y0)} m`], ["Type", sc.label],
          ...(l.compressible ? [["Note", "compressible (consolidation included)"] as [string, string]] : [])] } });
      });
      if (ground.improved) P.push({ id: "improved", label: "Ground to be improved", color: COL.improved, group: "Ground", info: { title: "Ground improvement zone", rows: [
        ["Target net SBC", `≥ ${Number(ground.improved.sbc_net).toFixed(0)} kPa`], ["Plan extent", `dia ${f2(2 * ground.improved.r)} m (minimum)`],
        ["Depth", `${f2(ground.improved.y1 - ground.improved.y0)} m below founding level`]] } });
      P.push({ id: "gwt", label: "Groundwater level", color: COL.gwt, group: "Ground", info: { title: "Groundwater", rows: [["Level", ground.gwt_y <= -0.005 ? `${f2(-ground.gwt_y)} m below ground` : "at ground level"]] } });
    }
    return P;
  }, [g, ground, rb]);

  const show = (id: string) => !hidden[id];
  const onPick = (id: string) => () => setPick((p) => (p === id ? null : id));
  const conc = xray ? 0.25 : 1;

  const vertItems = useMemo(() => {
    const v = rb.vertical; if (!v) return [];
    const out: number[][] = [];
    v.faces.forEach((f) => { for (let i = 0; i < f.count; i++) { const t = (2 * Math.PI * i) / f.count; out.push([f.r * Math.cos(t), (v.y0 + v.y1) / 2, f.r * Math.sin(t), v.y1 - v.y0, 0]); } });
    return out;
  }, [rb.vertical]);
  const ftgItems = useMemo(() => {
    const f = rb.footing_radial; if (!f) return [];
    const out: number[][] = [];
    const rm = (f.r0 + f.r1) / 2, L = f.r1 - f.r0;
    for (let i = 0; i < f.count; i++) { const t = (2 * Math.PI * i) / f.count; out.push([rm * Math.cos(t), f.y, rm * Math.sin(t), L, 3, t]); }
    return out;
  }, [rb.footing_radial]);
  const raftB = useMemo(() => (rb.raft_bottom?.bars ?? []).flatMap(([off, half]) => [[0, rb.raft_bottom!.y, off, 2 * half, 1], [off, rb.raft_bottom!.y_second, 0, 2 * half, 2]]), [rb.raft_bottom]);
  const raftT = useMemo(() => (rb.raft_top?.bars ?? []).flatMap(([off, half]) => [[0, rb.raft_top!.y, off, 2 * half, 1], [off, rb.raft_top!.y_second, 0, 2 * half, 2]]), [rb.raft_top]);
  const anchorItems = useMemo(() => (g.anchors?.positions ?? []).map(([x, z]) => [x, ((g.anchors?.y_bottom ?? 0) + (g.anchors?.y_top ?? 0)) / 2, z, (g.anchors?.y_top ?? 0) - (g.anchors?.y_bottom ?? 0), 0]), [g.anchors]);
  const plateItems = useMemo(() => anchorItems.map(([x, , z]) => [x, (g.anchors?.y_bottom ?? 0) + 0.015, z, 0.03, 0]), [anchorItems, g.anchors]);
  const pileItems = useMemo(() => (g.piles?.positions ?? []).map(([x, z]) => [x, ((g.piles?.y_bottom ?? 0) + (g.piles?.y_top ?? 0)) / 2, z, (g.piles?.y_top ?? 0) - (g.piles?.y_bottom ?? 0), 0]), [g.piles]);

  const staffX = useMemo(() => Math.max(...g.rings.map((r) => r.r_out), g.shell?.r ?? 5) + 2.4, [g]);
  const dimTicks = (d: { a: number[]; b: number[] }) => {
    const vert = Math.abs(d.a[1] - d.b[1]) > Math.abs(d.a[0] - d.b[0]);
    const t = 0.09;
    return [d.a, d.b].map((p) => (vert ? [[p[0] - t, p[1], p[2]], [p[0] + t, p[1], p[2]]] : [[p[0], p[1] - t, p[2]], [p[0], p[1] + t, p[2]]]) as [number, number, number][]);
  };
  const labels = useMemo(() => {
    const out: Label[] = [];
    g.dims.filter((d) => cats.includes(d.group ?? "foundation") || d.label === hiDim).forEach((d) => out.push({ key: `d-${d.label}`, kind: "dim", text: d.label, hi: d.label === hiDim, color: CAT_COL[d.group ?? "foundation"],
      at: [(d.a[0] + d.b[0]) / 2 + (Math.abs(d.a[1] - d.b[1]) > Math.abs(d.a[0] - d.b[0]) ? 0.05 : 0), (d.a[1] + d.b[1]) / 2, (d.a[2] + d.b[2]) / 2 + 0.05] }));
    (g.notes ?? []).filter((n) => cats.includes(n.group) || n.text === hiDim).forEach((n) => out.push({ key: `n-${n.text}`, kind: "note", text: n.text, hi: n.text === hiDim, color: CAT_COL[n.group], at: n.at as [number, number, number] }));
    if (cats.includes("levels") || (hiDim ?? "").startsWith("lv:")) (g.level_marks ?? []).filter((m) => cats.includes("levels") || `lv:${m.name}` === hiDim)
      .forEach((m) => out.push({ key: `m-${m.name}`, kind: "mark", text: `▽ ${m.label}  ${m.name}`, hi: `lv:${m.name}` === hiDim, at: [staffX - 0.55, m.y, 0.05] }));
    if (ground) {
      ground.layers.forEach((l, i) => { if (!hidden[`soil:${i}`]) out.push({ key: `s${i}`, kind: "soil", text: `${l.name}${l.thickness ? ` · ${l.thickness.toFixed(1)} m` : ""}`, at: [-soilR * 0.78, (l.y0 + l.y1) / 2, 0.05] }); });
      if (!hidden.gwt) out.push({ key: "gwt", kind: "gwt", text: `Groundwater ${ground.gwt_y <= -0.005 ? `${(-ground.gwt_y).toFixed(1)} m below ground` : "at ground level"}`, at: [soilR * 0.72, ground.gwt_y + 0.35, 0.05] });
      if (ground.improved && !hidden.improved) out.push({ key: "imp", kind: "imp", text: `Improved ground: net SBC ≥ ${Number(ground.improved.sbc_net).toFixed(0)} kPa`, at: [ground.improved.r * 0.45, (ground.improved.y0 + ground.improved.y1) / 2, 0.05] });
      if (!cats.includes("levels")) out.push({ key: "fgl", kind: "level", text: "Ground level ±0.00", at: [soilR * 0.9, 0.2, 0.05] });
    }
    if (view === "detail" || view === "rebar") {
      g.rings.forEach((r) => { if (r.kind !== "fill" && !hidden[`ring:${r.name}`]) out.push({ key: `p-${r.name}`, kind: "part", color: PART_COL[r.name] ?? "#666", text: r.name[0].toUpperCase() + r.name.slice(1), at: r.y1 - r.y0 < 0.25 ? [r.r_in + 0.35, r.y0 - 0.22, 0.1] : [(r.r_in + r.r_out) / 2, (r.y0 + r.y1) / 2, 0.1] }); });
      if (g.pad && !hidden["ring:tank pad fill"]) out.push({ key: "p-pad", kind: "part", color: "#c9a227", text: "Tank pad fill", at: [g.pad.r_out - 1.2, (g.pad.y0 + g.pad.y1) / 2, 0.1] });
    }
    return out;
  }, [g, ground, soilR, cats, hiDim, hidden, view, staffX]);

  const groups = ["Tank", "Foundation", "Reinforcement", "Ground"] as const;
  const isolate = (grp: string) => setHidden(Object.fromEntries(parts.map((p) => [p.id, p.group !== grp && !(grp === "Reinforcement" && p.group === "Foundation")])));
  const picked = parts.find((p) => p.id === pick);

  return (
    <div className="grid gap-3 lg:grid-cols-[1fr_260px]">
      <div className="relative overflow-hidden rounded-xl border border-line bg-gradient-to-b from-[#f4f8fc] via-[#e8eef5] to-[#dbe3ec]" style={{ height }}>
        <Canvas shadows camera={{ position: [40, 26, 40], fov: 38, near: 0.05, far: 900 }} gl={{ antialias: true, localClippingEnabled: true }} onPointerMissed={() => setPick(null)}>
          <ambientLight intensity={0.6} />
          <hemisphereLight args={["#ffffff", "#b39c7a", 0.35]} />
          <directionalLight position={[40, 60, 35]} intensity={1.15} castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} shadow-normalBias={0.06} />
          <directionalLight position={[-30, 25, -40]} intensity={0.3} />
          <OrbitControls makeDefault enableDamping dampingFactor={0.12} />
          <Camera view={view} g={g} nonce={nonce} />

          {ground?.layers.map((l, i) => show(`soil:${i}`) && (
            <Ringed key={`l${i}`} r_in={0} r_out={soilR} y0={l.y0} y1={l.y1} cut={cut} seg={96} z={0}
              color={tint(`soil:${i}`, (SOIL_COL[l.kind ?? "deeper"] ?? SOIL_COL.deeper).c)} opacity={cut ? (xray ? 0.3 : 1) : 0.3}
              onPick={onPick(`soil:${i}`)} picked={pick === `soil:${i}`} />
          ))}
          {ground?.improved && show("improved") && (
            <Ringed r_in={0} r_out={ground.improved.r} y0={ground.improved.y0} y1={ground.improved.y1 - 0.01} cut={cut}
              color={tint("improved", COL.improved)} opacity={xray ? 0.35 : 0.8} seg={96} z={0.015} onPick={onPick("improved")} picked={pick === "improved"} />
          )}
          {ground && show("gwt") && (
            <mesh position={[0, ground.gwt_y + 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]}>
              <circleGeometry args={[soilR * 1.001, 96]} />
              <meshBasicMaterial color={COL.gwt} transparent opacity={0.35} side={THREE.DoubleSide} depthWrite={false} clippingPlanes={cut ? [CUT] : []} />
            </mesh>
          )}

          {[...g.rings, ...(g.pad ? [g.pad] : [])].map((r) => {
            const id = `ring:${r.name}`;
            if (!show(id)) return null;
            const p = parts.find((q) => q.id === id);
            return <Ringed key={id} {...r} color={tint(id, p?.color ?? "#999")} cut={cut} z={r.kind === "concrete" ? 0.045 : r.kind === "pcc" ? 0.042 : 0.035}
              opacity={r.kind === "concrete" ? conc : r.kind === "fill" ? (xray ? 0.25 : 1) : 1}
              onPick={onPick(id)} picked={(pick === id || hov === id) && !(showFail && fails[id])} hover={(on) => setHov(on ? id : null)} />;
          })}
          {show("anchors") && <Bars items={anchorItems} dia={Math.max(g.anchors?.dia ?? 0.048, 0.03)} color={tint("anchors", COL.anchor)} cut={cut} onPick={onPick("anchors")} />}
          {show("anchors") && g.anchors?.plate && <Bars items={plateItems} dia={g.anchors.plate * 1.13} color={COL.plate} cut={cut} onPick={onPick("anchors")} />}
          {show("piles") && g.piles && <Bars items={pileItems} dia={g.piles.dia} color={tint("piles", COL.pile)} cut={cut} onPick={onPick("piles")} />}

          {show("hoops") && (rb.hoops ?? []).map((h, i) => <Hoop key={i} r={h.r} y={h.y} dia={Math.max(h.dia, 0.012)} color={tint("hoops", COL.hoop)} cut={cut} onPick={onPick("hoops")} />)}
          {show("vert") && rb.vertical && <Bars items={vertItems} dia={Math.max(rb.vertical.dia, 0.01)} color={tint("vert", COL.vert)} cut={cut} onPick={onPick("vert")} />}
          {show("ftg") && rb.footing_radial && <Bars items={ftgItems} dia={Math.max(rb.footing_radial.dia, 0.01)} color={tint("ftg", COL.ftgBar)} cut={cut} onPick={onPick("ftg")} />}
          {show("raftB") && rb.raft_bottom && <Bars items={raftB} dia={Math.max(rb.raft_bottom.dia, 0.012)} color={tint("raftB", COL.raftBot)} cut={cut} onPick={onPick("raftB")} />}
          {show("raftT") && rb.raft_top && <Bars items={raftT} dia={Math.max(rb.raft_top.dia, 0.012)} color={tint("raftT", COL.raftTop)} cut={cut} onPick={onPick("raftT")} />}

          {show("bottom") && g.bottom_plate && <Ringed r_in={0} r_out={g.bottom_plate.r} y0={g.bottom_plate.y} y1={g.bottom_plate.y + Math.max(g.bottom_plate.t, 0.03)} color={tint("bottom", COL.bottom)} cut={cut} z={0.05} onPick={onPick("bottom")} picked={pick === "bottom"} />}
          {show("shell") && g.shell?.courses.map((c, i) => <Shell key={c.n} r={g.shell!.r} y0={c.y0} y1={c.y1} color={i % 2 ? COL.shellB : COL.shellA} cut={cut} onPick={onPick("shell")} picked={pick === "shell"} />)}
          {show("liquid") && g.liquid && <Ringed r_in={0} r_out={g.liquid.r * 0.995} y0={g.liquid.y0 + 0.04} y1={g.liquid.y1} color={COL.liquid} opacity={0.38} cut={cut} seg={96} z={0.06} />}
          {show("roof") && g.roof && g.roof.type !== "floating" && <Roof r={g.roof.r} y={g.roof.y_base} rise={g.roof.rise} cut={cut} />}

          {g.dims.filter((d) => cats.includes(d.group ?? "foundation") || d.label === hiDim).map((d) => {
            const hi = d.label === hiDim, col = hi ? "#f59e0b" : CAT_COL[d.group ?? "foundation"];
            return (
              <group key={d.label}>
                <Line points={[d.a as [number, number, number], d.b as [number, number, number]]} color={col} lineWidth={hi ? 3.5 : 1.6} depthTest={false} renderOrder={10} />
                {dimTicks(d).map((tk, i) => <Line key={i} points={tk} color={col} lineWidth={hi ? 3 : 1.6} depthTest={false} renderOrder={10} />)}
              </group>
            );
          })}
          {(cats.includes("levels") || (hiDim ?? "").startsWith("lv:")) && (g.level_marks ?? []).map((m) => {
            const hi = `lv:${m.name}` === hiDim;
            if (!cats.includes("levels") && !hi) return null;
            return <Line key={m.name} points={[[staffX - 0.5, m.y, 0.05], [staffX + 0.3, m.y, 0.05]]} color={hi ? "#f59e0b" : CAT_COL.levels} lineWidth={hi ? 3.5 : 2} depthTest={false} renderOrder={10} />;
          })}
          {cats.includes("levels") && (g.level_marks ?? []).length > 1 && (
            <Line points={[[staffX, Math.min(...g.level_marks!.map((m) => m.y)), 0.02], [staffX, Math.max(...g.level_marks!.map((m) => m.y)), 0.02]]} color={CAT_COL.levels} lineWidth={1} dashed dashSize={0.2} gapSize={0.15} depthTest={false} renderOrder={10} />
          )}
          <Labels labels={labels} refs={refs} />
        </Canvas>

        <div className="pointer-events-none absolute inset-0">
          {labels.map((l, i) => (
            <div key={l.key} ref={(el) => { refs.current[i] = el; }} style={{ position: "absolute", left: 0, top: 0, display: "none", ...(l.kind === "part" ? { background: l.color } : {}), ...(l.kind === "dim" ? { color: l.color } : {}), ...(l.kind === "note" ? { borderLeftColor: l.color } : {}) }}
              className={`whitespace-nowrap rounded-md px-1.5 py-0.5 text-[11px] font-medium shadow ${l.hi ? "z-10 scale-110 !bg-[#fde68a] ring-2 ring-[#f59e0b]" : ""} ${{
                dim: "bg-white/95 font-mono ring-1 ring-black/10", note: "border-l-4 bg-white/95 text-ink", mark: "bg-[#fff7ed]/95 font-mono text-[#b45309] ring-1 ring-[#b45309]/30", soil: "bg-black/55 text-white",
                gwt: "bg-[#1e7ae6] text-white", imp: "bg-[#2fb36b] text-white", level: "bg-white/90 text-steel", part: "text-white ring-1 ring-black/10",
              }[l.kind]}`}>{l.text}</div>
          ))}
        </div>

        <div className="absolute left-3 right-[262px] top-3 flex flex-wrap gap-1.5">
          {([["3d", "3D view"], ["section", "Section"], ["detail", "Foundation close-up"], ["rebar", "Reinforcement"], ...(g.anchors?.n ? [["anchor", "Anchor bolt"]] : []), ...(g.ground ? [["ground", "Ground & treated zone"]] : []), ["top", "Plan"]] as [View, string][]).map(([v, t]) => (
            <button key={v} type="button" onClick={() => go(v)}
              className={`rounded-full px-3 py-1 text-xs font-medium shadow-sm ${view === v ? "bg-accent text-white" : "bg-white/90 text-ink hover:bg-white"}`}>{t}</button>
          ))}
        </div>
        <div className="absolute right-3 top-3 flex flex-col gap-1 rounded-lg bg-white/90 px-3 py-2 text-xs shadow-sm">
          {([["Cut through the centre", cut, setCut], ["X-ray concrete (see bars)", xray, setXray]] as [string, boolean, (b: boolean) => void][]).map(([t, v, f]) => (
            <label key={t} className="flex items-center gap-2"><input type="checkbox" checked={v} onChange={(e) => f(e.target.checked)} className="h-3.5 w-3.5 accent-[#1d4e89]" />{t}</label>
          ))}
          <div className="mt-1 border-t border-line pt-1.5 text-[10px] font-semibold uppercase tracking-wider text-nc">Measurements</div>
          <div className="flex max-w-[230px] flex-wrap gap-1">
            {MCATS.map(([k, t]) => {
              const on = cats.includes(k);
              return <button key={k} type="button" onClick={() => setCats((c) => (on ? c.filter((x) => x !== k) : [...c, k]))}
                className={`rounded-full px-2 py-0.5 text-[10px] font-medium ring-1 ${on ? "text-white" : "bg-white text-steel ring-line"}`}
                style={on ? { background: CAT_COL[k], boxShadow: "none" } : {}}>{t}</button>;
            })}
            <button type="button" onClick={() => setCats(cats.length === MCATS.length ? [] : MCATS.map(([k]) => k))} className="px-1 text-[10px] text-accent hover:underline">{cats.length === MCATS.length ? "none" : "all"}</button>
          </div>
        </div>
        {nFail > 0 && (
          <div className="absolute bottom-3 right-3 max-w-[55%] rounded-lg bg-white/95 px-3 py-2 text-xs shadow ring-1 ring-fail/30">
            <label className="flex items-center gap-2 font-semibold text-fail">
              <input type="checkbox" checked={showFail} onChange={(e) => setShowFail(e.target.checked)} className="h-3.5 w-3.5 accent-[#dc2626]" />
              {nFail} part{nFail === 1 ? "" : "s"} failing a check, shown in red</label>
            {showFail && <div className="mt-1 flex flex-wrap gap-1">{Object.entries(fails).map(([pid, cs]) => {
              const pp = parts.find((q) => q.id === pid);
              return pp ? <button key={pid} type="button" onClick={() => setPick(pid)} className="rounded bg-fail-bg px-1.5 py-0.5 text-fail hover:underline" title={cs.map((c) => c.name).join("; ")}>{pp.label}</button> : null;
            })}</div>}
          </div>
        )}
        {picked ? (
          <div className="absolute bottom-3 left-3 w-72 rounded-lg bg-white/95 p-3 text-xs shadow-lg ring-1 ring-black/5">
            <div className="mb-1.5 flex items-center gap-2"><span className="h-3 w-3 rounded-sm" style={{ background: picked.color }} /><span className="text-sm font-semibold">{picked.info.title}</span>
              <button type="button" onClick={() => setPick(null)} className="ml-auto text-steel">✕</button></div>
            <table className="w-full"><tbody>{picked.info.rows.map(([k, v]) => <tr key={k} className="border-t border-line"><td className="py-0.5 pr-2 text-steel">{k}</td><td className="num py-0.5 text-right">{v}</td></tr>)}</tbody></table>
            {fails[picked.id] && (
              <div className="mt-2 rounded bg-fail-bg/60 p-1.5 text-fail">
                <div className="font-semibold">Failing here</div>
                {fails[picked.id].map((c) => <div key={c.check_id}>✗ {c.name}{c.demand != null && c.capacity != null ? `: ${fmtN(c.demand)} vs ${fmtN(c.capacity)} ${c.unit !== "-" ? c.unit : ""}` : ""}</div>)}
              </div>
            )}
            {focusIds.includes(picked.id) && focus && !fails[picked.id] && <div className="mt-2 rounded bg-[#fef9c3] p-1.5">Highlighted for: {focus.title}</div>}
          </div>
        ) : <div className="absolute bottom-3 left-3 rounded bg-white/80 px-2 py-1 text-[10px] text-steel">Click any part for its sizes · drag to rotate · scroll to zoom · metres</div>}
      </div>

      <div className="max-h-[680px] overflow-auto rounded-xl border border-line bg-white p-3 text-xs">
        <div className="mb-2 flex items-center gap-1 rounded-lg bg-paper p-0.5">
          {([["parts", "Parts"], ["measure", `Measurements (${g.dims.length + (g.level_marks?.length ?? 0) + (g.notes?.length ?? 0)})`]] as ["parts" | "measure", string][]).map(([k, t]) => (
            <button key={k} type="button" onClick={() => setPanel(k)} className={`flex-1 rounded-md px-2 py-1 text-xs font-medium ${panel === k ? "bg-white shadow-sm" : "text-steel"}`}>{t}</button>))}
        </div>
        {panel === "measure" && (
          <div>
            <p className="mb-2 text-[11px] text-steel">Click a measurement to light it up in the model.</p>
            {MCATS.map(([k, t]) => {
              const ds = k === "levels" ? (g.level_marks ?? []).map((m) => ({ id: `lv:${m.name}`, text: `${m.label}  ${m.name}` }))
                : [...g.dims.filter((d) => (d.group ?? "foundation") === k).map((d) => ({ id: d.label, text: d.label })), ...(g.notes ?? []).filter((n) => n.group === k).map((n) => ({ id: n.text, text: n.text }))];
              if (!ds.length) return null;
              return (
                <div key={k} className="mb-3">
                  <div className="mb-1 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider" style={{ color: CAT_COL[k] }}><span className="h-2 w-2 rounded-full" style={{ background: CAT_COL[k] }} />{t}</div>
                  {ds.map((d) => (
                    <button key={d.id} type="button" onClick={() => setHiDim((h) => (h === d.id ? null : d.id))}
                      className={`block w-full rounded px-1.5 py-1 text-left font-mono text-[11px] ${hiDim === d.id ? "bg-[#fde68a]" : "hover:bg-paper"}`}>{d.text}</button>
                  ))}
                </div>
              );
            })}
          </div>
        )}
        {panel === "parts" && <div className="mb-2 flex items-center justify-between"><span className="text-sm font-semibold">Parts</span>
          <button type="button" onClick={() => setHidden({})} className="text-accent hover:underline">show all</button></div>}
        {panel === "parts" && groups.map((grp) => {
          const ps = parts.filter((p) => p.group === grp);
          if (!ps.length) return null;
          return (
            <div key={grp} className="mb-3">
              <div className="mb-1 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-nc">
                <span>{grp}</span>
                <button type="button" onClick={() => isolate(grp)} className="normal-case tracking-normal text-accent hover:underline">only this</button>
              </div>
              {ps.map((p) => (
                <div key={p.id} className={`flex items-center gap-2 rounded px-1.5 py-1 ${pick === p.id ? "bg-[#fef9c3]" : "hover:bg-paper"}`}>
                  <input type="checkbox" checked={show(p.id)} onChange={(e) => setHidden((h) => ({ ...h, [p.id]: !e.target.checked }))} className="h-3.5 w-3.5 accent-[#1d4e89]" />
                  <span className="h-3 w-3 shrink-0 rounded-sm ring-1 ring-black/10" style={{ background: fails[p.id] && showFail ? RED : p.color }} />
                  <button type="button" onClick={() => setPick(p.id)} className={`min-w-0 flex-1 truncate text-left ${fails[p.id] ? "font-semibold text-fail" : focusIds.includes(p.id) ? "font-semibold" : ""}`} title={p.label}>{p.label}</button>
                  {fails[p.id] && <span className="shrink-0 rounded bg-fail-bg px-1 text-[10px] font-semibold text-fail" title={fails[p.id].map((c) => c.name).join("; ")}>✗ {fails[p.id].length}</span>}
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
