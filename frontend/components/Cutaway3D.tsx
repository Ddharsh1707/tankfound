"use client";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Line, OrbitControls } from "@react-three/drei";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { Geometry, Ring } from "@/lib/types";

/** Colours: one per material and per soil type, so the drawing reads at a glance. */
export const SOIL_COL: Record<string, { c: string; label: string }> = {
  fill: { c: "#a07850", label: "Topsoil / fill" },
  clay: { c: "#c8763a", label: "Clay" },
  "soft clay": { c: "#9b5a8a", label: "Soft / compressible clay" },
  sand: { c: "#e6c35c", label: "Sand" },
  gravel: { c: "#9aa3ab", label: "Gravel" },
  rock: { c: "#6c6f86", label: "Rock" },
  deeper: { c: "#c9b79c", label: "Soil (from soil data)" },
};
const COL = {
  concrete: "#d3d7dc", concreteCut: "#b4bac2", pcc: "#7f8790", pad: "#e8d29a", shell: "#2f6fb5", roof: "#24588f",
  liquid: "#4fb0ff", anchor: "#1f2329", pile: "#8f99a5", improved: "#2fb36b", gwt: "#1e7ae6", dim: "#0b3d7a",
};

const CUT = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0);   // section through the centre: keeps z <= 0

function Ringed({ r_in, r_out, y0, y1, color, cutColor, opacity = 1, cut, seg = 128, z = 0.03 }: {
  r_in: number; r_out: number; y0: number; y1: number; color: string; cutColor?: string; opacity?: number; cut: boolean; seg?: number; z?: number;
}) {
  const geo = useMemo(() => new THREE.LatheGeometry([new THREE.Vector2(r_in, y0), new THREE.Vector2(r_out, y0),
    new THREE.Vector2(r_out, y1), new THREE.Vector2(r_in, y1), new THREE.Vector2(r_in, y0)], seg), [r_in, r_out, y0, y1, seg]);
  const tr = opacity < 1;
  return (
    <group>
      <mesh geometry={geo} castShadow receiveShadow>
        <meshStandardMaterial color={color} roughness={0.85} side={THREE.DoubleSide} transparent={tr} opacity={opacity}
          depthWrite={!tr} clippingPlanes={cut ? [CUT] : []} />
      </mesh>
      {cut && [1, -1].map((s) => (
        <mesh key={s} position={[s * (r_in + r_out) / 2, (y0 + y1) / 2, z]}>
          <planeGeometry args={[Math.max(r_out - r_in, 0.001), Math.max(y1 - y0, 0.001)]} />
          <meshStandardMaterial color={cutColor ?? color} roughness={0.95} side={THREE.DoubleSide} transparent={tr}
            opacity={tr ? Math.min(1, opacity * 1.5) : 1} depthWrite={!tr} />
        </mesh>
      ))}
    </group>
  );
}

function Shell({ r, y0, y1, cut }: { r: number; y0: number; y1: number; cut: boolean }) {
  const geo = useMemo(() => new THREE.LatheGeometry([new THREE.Vector2(r, y0), new THREE.Vector2(r, y1)], 160), [r, y0, y1]);
  return (
    <mesh geometry={geo}>
      <meshStandardMaterial color={COL.shell} side={THREE.DoubleSide} roughness={0.45} metalness={0.4}
        clippingPlanes={cut ? [CUT] : []} />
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

function Rods({ items, dia, y0, y1, color, cut }: { items: [number, number][]; dia: number; y0: number; y1: number; color: string; cut: boolean }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  useEffect(() => {
    const m = new THREE.Matrix4();
    items.forEach(([x, z], i) => { m.makeTranslation(x, (y0 + y1) / 2, z); ref.current?.setMatrixAt(i, m); });
    if (ref.current) ref.current.instanceMatrix.needsUpdate = true;
  }, [items, y0, y1]);
  return (
    <instancedMesh key={items.length} ref={ref} args={[undefined, undefined, items.length]}>
      <cylinderGeometry args={[dia / 2, dia / 2, y1 - y0, 12]} />
      <meshStandardMaterial color={color} metalness={0.3} roughness={0.5} clippingPlanes={cut ? [CUT] : []} />
    </instancedMesh>
  );
}

type Label = { key: string; text: string; at: [number, number, number]; kind: "dim" | "soil" | "gwt" | "imp" | "level" };

function Labels({ labels, refs }: { labels: Label[]; refs: React.RefObject<(HTMLDivElement | null)[]> }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    labels.forEach((l, i) => {
      const el = refs.current?.[i];
      if (!el) return;
      v.set(...l.at).project(camera);
      el.style.display = v.z > 1 || v.z < -1 ? "none" : "block";
      el.style.transform = `translate(-50%, -50%) translate(${((v.x + 1) / 2) * size.width}px, ${((1 - v.y) / 2) * size.height}px)`;
    });
  });
  return null;
}

type View = "3d" | "section" | "detail" | "top";

function Camera({ view, g, nonce }: { view: View; g: Geometry; nonce: number }) {
  const { camera, controls, gl } = useThree();
  useEffect(() => { gl.localClippingEnabled = true; }, [gl]);
  useEffect(() => {
    const c = controls as unknown as OrbitControlsImpl | null;
    const R = g.shell?.r ?? 12, H = g.roof?.y_base ?? 15;
    const f = g.rings.find((r) => r.name === "footing") ?? g.rings.find((r) => r.name === "ringwall") ?? g.rings.find((r) => r.name === "raft");
    let pos: number[], tgt: number[];
    if (view === "section") { pos = [0, H * 0.2, R * 3.6]; tgt = [0, H * 0.15, 0]; }
    else if (view === "top") { pos = [0, R * 5, 0.01]; tgt = [0, 0, 0]; }
    else if (view === "detail") {
      const x = f ? (f.r_in + f.r_out) / 2 : R; const y = f ? (f.y0 + f.y1) / 2 : 0;
      pos = [x + 1.5, y + 1.5, 9]; tgt = [x, y - 0.5, 0];
    } else { pos = [R * 2.6, H * 1.25, R * 2.6]; tgt = [0, H * 0.2, 0]; }
    camera.position.set(pos[0], pos[1], pos[2]);
    if (c) { c.target.set(tgt[0], tgt[1], tgt[2]); c.update(); } else camera.lookAt(tgt[0], tgt[1], tgt[2]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, nonce, controls]);
  return null;
}

/** Engineering cutaway: tank, foundation and the ground under it, cut through the centre, with dimensions and soil colours. */
export default function Cutaway3D({ g, height = 620 }: { g: Geometry; height?: number }) {
  const [view, setView] = useState<View>("3d");
  const [nonce, setNonce] = useState(0);
  const [cut, setCut] = useState(true);
  const [showLiquid, setShowLiquid] = useState(true);
  const [showDims, setShowDims] = useState(true);
  const refs = useRef<(HTMLDivElement | null)[]>([]);
  const go = (v: View) => { setView(v); setNonce((n) => n + 1); if (v !== "top") setCut(true); };

  const ground = g.ground;
  const soilR = ground?.extent_r ?? 20;
  const anchors = useMemo(() => (g.anchors?.positions ?? []).map(([x, z]) => [x, z] as [number, number]), [g.anchors]);
  const piles = useMemo(() => (g.piles?.positions ?? []).map(([x, z]) => [x, z] as [number, number]), [g.piles]);
  const ringColor = (r: Ring) => r.kind === "pcc" ? COL.pcc : r.kind === "fill" ? COL.pad : COL.concrete;

  const labels = useMemo(() => {
    const out: Label[] = [];
    if (showDims) g.dims.forEach((d) => out.push({ key: `d-${d.label}`, kind: "dim", text: d.label,
      at: [(d.a[0] + d.b[0]) / 2, (d.a[1] + d.b[1]) / 2, (d.a[2] + d.b[2]) / 2] }));
    if (ground) {
      ground.layers.forEach((l, i) => out.push({ key: `s${i}`, kind: "soil",
        text: `${l.name}${l.thickness ? ` · ${l.thickness.toFixed(1)} m` : ""}`, at: [-soilR * 0.78, (l.y0 + l.y1) / 2, 0.05] }));
      out.push({ key: "gwt", kind: "gwt", text: `Groundwater ${ground.gwt_y <= -0.005 ? `${(-ground.gwt_y).toFixed(1)} m below ground` : "at ground level"}`,
        at: [soilR * 0.72, ground.gwt_y + 0.35, 0.05] });
      if (ground.improved) out.push({ key: "imp", kind: "imp",
        text: `Improved ground: net SBC ≥ ${Number(ground.improved.sbc_net).toFixed(0)} kPa`,
        at: [ground.improved.r * 0.45, (ground.improved.y0 + ground.improved.y1) / 2, 0.05] });
      out.push({ key: "fgl", kind: "level", text: "Ground level ±0.00", at: [soilR * 0.9, 0.2, 0.05] });
    }
    return out;
  }, [g, ground, soilR, showDims]);

  const legend: { c: string; t: string }[] = [
    { c: COL.shell, t: "Tank shell" }, ...(showLiquid && g.liquid ? [{ c: COL.liquid, t: "Liquid (operating level)" }] : []),
    { c: COL.concrete, t: "Reinforced concrete" }, { c: COL.pad, t: "Tank pad (compacted fill)" },
    ...(g.rings.some((r) => r.kind === "pcc") ? [{ c: COL.pcc, t: "PCC blinding" }] : []),
    ...(anchors.length ? [{ c: COL.anchor, t: `Anchor bolts (${anchors.length})` }] : []),
    ...(piles.length ? [{ c: COL.pile, t: `Piles (${piles.length})` }] : []),
    ...(ground?.improved ? [{ c: COL.improved, t: "Ground to be improved" }] : []),
    ...Array.from(new Set((ground?.layers ?? []).map((l) => l.kind ?? "deeper"))).map((k) => ({ c: (SOIL_COL[k] ?? SOIL_COL.deeper).c, t: (SOIL_COL[k] ?? SOIL_COL.deeper).label })),
    ...(ground ? [{ c: COL.gwt, t: "Groundwater level" }] : []),
  ];

  return (
    <div className="relative overflow-hidden rounded-xl border border-line bg-gradient-to-b from-[#f4f8fc] via-[#e8eef5] to-[#dbe3ec]" style={{ height }}>
      <Canvas shadows camera={{ position: [40, 26, 40], fov: 38, near: 0.1, far: 900 }} gl={{ antialias: true, localClippingEnabled: true }}>
        <ambientLight intensity={0.6} />
        <hemisphereLight args={["#ffffff", "#b39c7a", 0.35]} />
        <directionalLight position={[40, 60, 35]} intensity={1.15} castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} shadow-normalBias={0.06} />
        <directionalLight position={[-30, 25, -40]} intensity={0.3} />
        <OrbitControls makeDefault enableDamping dampingFactor={0.12} />
        <Camera view={view} g={g} nonce={nonce} />

        {/* ground, coloured by soil type */}
        {ground?.layers.map((l, i) => (
          <Ringed key={`l${i}`} r_in={0} r_out={soilR} y0={l.y0} y1={l.y1} cut={cut} seg={96} z={0}
            color={(SOIL_COL[l.kind ?? "deeper"] ?? SOIL_COL.deeper).c} opacity={cut ? 1 : 0.35} />
        ))}
        {ground?.improved && (
          <Ringed r_in={0} r_out={ground.improved.r} y0={ground.improved.y0} y1={ground.improved.y1 - 0.01} cut={cut}
            color={COL.improved} cutColor="#38c27a" opacity={0.85} seg={96} z={0.015} />
        )}
        {ground && (
          <mesh position={[0, ground.gwt_y + 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]}>
            <circleGeometry args={[soilR * 1.001, 96]} />
            <meshBasicMaterial color={COL.gwt} transparent opacity={0.35} side={THREE.DoubleSide} depthWrite={false} clippingPlanes={cut ? [CUT] : []} />
          </mesh>
        )}

        {/* foundation */}
        {g.rings.map((r) => (
          <Ringed key={`${r.name}-${r.r_in}-${r.y0}`} {...r} color={ringColor(r)} cutColor={r.kind === "concrete" ? COL.concreteCut : undefined} cut={cut} z={r.kind === "concrete" ? 0.045 : 0.04} />
        ))}
        {g.pad && <Ringed {...g.pad} color={COL.pad} cut={cut} z={0.035} />}
        {anchors.length > 0 && g.anchors?.y_bottom !== undefined && g.anchors?.y_top !== undefined && (
          <Rods items={anchors} dia={Math.max((g.anchors.dia ?? 48) / 1000, 0.04)} y0={g.anchors.y_bottom} y1={g.anchors.y_top} color={COL.anchor} cut={cut} />
        )}
        {piles.length > 0 && g.piles && <Rods items={piles} dia={g.piles.dia} y0={g.piles.y_bottom} y1={g.piles.y_top} color={COL.pile} cut={cut} />}

        {/* tank */}
        {g.bottom_plate && <Ringed r_in={0} r_out={g.bottom_plate.r} y0={g.bottom_plate.y} y1={g.bottom_plate.y + Math.max(g.bottom_plate.t, 0.03)} color="#3b4a5c" cut={cut} />}
        {g.shell && g.shell.courses.length > 0 && <Shell r={g.shell.r} y0={g.shell.courses[0].y0} y1={g.shell.courses[g.shell.courses.length - 1].y1} cut={cut} />}
        {showLiquid && g.liquid && <Ringed r_in={0} r_out={g.liquid.r * 0.995} y0={g.liquid.y0} y1={g.liquid.y1} color={COL.liquid} opacity={0.42} cut={cut} seg={96} z={0.05} />}
        {g.roof && g.roof.type !== "floating" && <Roof r={g.roof.r} y={g.roof.y_base} rise={g.roof.rise} cut={cut} />}

        {showDims && g.dims.map((d) => <Line key={d.label} points={[d.a as [number, number, number], d.b as [number, number, number]]} color={COL.dim} lineWidth={1.6} />)}
        <Labels labels={labels} refs={refs} />
      </Canvas>

      <div className="pointer-events-none absolute inset-0">
        {labels.map((l, i) => (
          <div key={l.key} ref={(el) => { refs.current[i] = el; }} style={{ position: "absolute", left: 0, top: 0, display: "none" }}
            className={`whitespace-nowrap rounded-md px-1.5 py-0.5 text-[11px] font-medium shadow ${{
              dim: "bg-white/95 font-mono text-[#0b3d7a] ring-1 ring-[#0b3d7a]/20",
              soil: "bg-black/55 text-white",
              gwt: "bg-[#1e7ae6] text-white",
              imp: "bg-[#2fb36b] text-white",
              level: "bg-white/90 text-steel",
            }[l.kind]}`}>{l.text}</div>
        ))}
      </div>

      <div className="absolute left-3 top-3 flex flex-wrap gap-1.5">
        {([["3d", "3D view"], ["section", "Section"], ["detail", "Foundation close-up"], ["top", "Plan"]] as [View, string][]).map(([v, t]) => (
          <button key={v} type="button" onClick={() => go(v)}
            className={`rounded-full px-3 py-1 text-xs font-medium shadow-sm ${view === v ? "bg-accent text-white" : "bg-white/90 text-ink hover:bg-white"}`}>{t}</button>
        ))}
      </div>
      <div className="absolute right-3 top-3 flex flex-col gap-1 rounded-lg bg-white/90 px-3 py-2 text-xs shadow-sm">
        {([["Cut through the centre", cut, setCut], ["Show liquid", showLiquid, setShowLiquid], ["Dimensions", showDims, setShowDims]] as [string, boolean, (b: boolean) => void][]).map(([t, v, f]) => (
          <label key={t} className="flex items-center gap-2"><input type="checkbox" checked={v} onChange={(e) => f(e.target.checked)} className="h-3.5 w-3.5 accent-[#1d4e89]" />{t}</label>
        ))}
      </div>
      <div className="absolute bottom-3 left-3 max-w-[60%] rounded-lg bg-white/92 px-3 py-2 text-[11px] shadow-sm">
        <div className="mb-1 font-semibold text-steel">Legend</div>
        <div className="grid grid-cols-2 gap-x-4 gap-y-0.5">
          {legend.map((x) => <div key={x.t} className="flex items-center gap-1.5"><span className="inline-block h-3 w-3 rounded-sm ring-1 ring-black/10" style={{ background: x.c }} />{x.t}</div>)}
        </div>
      </div>
      <div className="absolute bottom-3 right-3 rounded bg-white/80 px-2 py-1 text-[10px] text-steel">Drag to rotate · scroll to zoom · all dimensions in metres</div>
    </div>
  );
}
