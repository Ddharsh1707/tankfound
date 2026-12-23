"use client";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Line, OrbitControls } from "@react-three/drei";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { Geometry, Ring } from "@/lib/types";

export type PartStatus = Partial<Record<"ringwall" | "footing" | "anchors" | "ground" | "piles", "FAIL" | "OK">>;

const COL = {
  concrete: "#b8bcc2", pcc: "#8d939b", fill: "#c9b48a", shell: "#5f7894", roof: "#4c6580",
  liquid: "#3d7cc9", anchor: "#2b2f36", hoop: "#a5462b", vert: "#c4572f", fail: "#d23b2b",
  soilComp: "#9c7b55", soil: "#c7b28b", gwt: "#2f7fd8",
};

const VIEWS = {
  iso: { pos: [42, 26, 42], target: [0, 6, 0] },
  front: { pos: [0, 9, 62], target: [0, 7, 0] },
  top: { pos: [0, 75, 0.01], target: [0, 0, 0] },
  detail: { pos: [0, 0, 0], target: [0, 0, 0] },
} as const;
type View = keyof typeof VIEWS;

const CUT = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0); // keeps z <= 0

function Lathe({ r_in, r_out, y0, y1, color, opacity = 1, section, seg = 128 }: {
  r_in: number; r_out: number; y0: number; y1: number; color: string; opacity?: number; section: boolean; seg?: number;
}) {
  const geo = useMemo(() => {
    const pts = [new THREE.Vector2(r_in, y0), new THREE.Vector2(r_out, y0), new THREE.Vector2(r_out, y1),
      new THREE.Vector2(r_in, y1), new THREE.Vector2(r_in, y0)];
    return new THREE.LatheGeometry(pts, seg);
  }, [r_in, r_out, y0, y1, seg]);
  const transparent = opacity < 1;
  return (
    <group>
      <mesh geometry={geo} castShadow receiveShadow>
        <meshStandardMaterial color={color} roughness={0.85} metalness={0.05} side={THREE.DoubleSide}
          transparent={transparent} opacity={opacity} depthWrite={!transparent}
          clippingPlanes={section ? [CUT] : []} />
      </mesh>
      {section && [1, -1].map((s) => (
        // solid cut face on the section plane
        <mesh key={s} position={[s * (r_in + r_out) / 2, (y0 + y1) / 2, 0]}>
          <planeGeometry args={[r_out - r_in, y1 - y0]} />
          <meshStandardMaterial color={color} roughness={0.9} side={THREE.DoubleSide}
            transparent={transparent} opacity={transparent ? Math.min(1, opacity * 1.6) : 1} depthWrite={!transparent} />
        </mesh>
      ))}
    </group>
  );
}

function Surface({ r, y0, y1, color, section }: { r: number; y0: number; y1: number; color: string; section: boolean }) {
  const geo = useMemo(() => new THREE.LatheGeometry([new THREE.Vector2(r, y0), new THREE.Vector2(r, y1)], 160), [r, y0, y1]);
  return (
    <mesh geometry={geo}>
      <meshStandardMaterial color={color} side={THREE.DoubleSide} roughness={0.55} metalness={0.35}
        polygonOffset polygonOffsetFactor={1} polygonOffsetUnits={1} clippingPlanes={section ? [CUT] : []} />
    </mesh>
  );
}

function Roof({ r, y, rise, section }: { r: number; y: number; rise: number; section: boolean }) {
  const geo = useMemo(() => {
    const pts: THREE.Vector2[] = [];
    for (let i = 0; i <= 24; i++) {
      const x = r * (1 - i / 24);
      pts.push(new THREE.Vector2(x, y + rise * (1 - x / r)));
    }
    return new THREE.LatheGeometry(pts, 128);
  }, [r, y, rise]);
  return (
    <mesh geometry={geo}>
      <meshStandardMaterial color={COL.roof} side={THREE.DoubleSide} roughness={0.6} metalness={0.3}
        clippingPlanes={section ? [CUT] : []} />
    </mesh>
  );
}

function Instanced({ items, dia, y0, y1, color, section }: {
  items: [number, number][]; dia: number; y0: number; y1: number; color: string; section: boolean;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  useEffect(() => {
    const m = new THREE.Matrix4();
    items.forEach(([x, z], i) => { m.makeTranslation(x, (y0 + y1) / 2, z); ref.current?.setMatrixAt(i, m); });
    if (ref.current) ref.current.instanceMatrix.needsUpdate = true;
  }, [items, y0, y1]);
  return (
    <instancedMesh key={items.length} ref={ref} args={[undefined, undefined, items.length]}>
      <cylinderGeometry args={[dia / 2, dia / 2, y1 - y0, 10]} />
      <meshStandardMaterial color={color} metalness={0.5} roughness={0.4} clippingPlanes={section ? [CUT] : []} />
    </instancedMesh>
  );
}

function Dim({ a, b }: { a: number[]; b: number[] }) {
  return <Line points={[a as [number, number, number], b as [number, number, number]]} color="#1d4e89" lineWidth={1.2} />;
}

type Label = { key: string; text: string; at: [number, number, number]; style: "dim" | "gwt" | "soil" };

/** Projects label anchor points to screen space every frame and moves the overlay divs. */
function LabelProjector({ labels, refs }: { labels: Label[]; refs: React.RefObject<(HTMLDivElement | null)[]> }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    labels.forEach((l, i) => {
      const el = refs.current?.[i];
      if (!el) return;
      v.set(l.at[0], l.at[1], l.at[2]).project(camera);
      const behind = v.z > 1 || v.z < -1;
      el.style.display = behind ? "none" : "block";
      el.style.transform = `translate(-50%, -50%) translate(${((v.x + 1) / 2) * size.width}px, ${((1 - v.y) / 2) * size.height}px)`;
    });
  });
  return null;
}

function CameraRig({ view, g, nonce }: { view: View; g: Geometry; nonce: number }) {
  const { camera, controls, gl } = useThree();
  useEffect(() => { gl.localClippingEnabled = true; }, [gl]);
  useEffect(() => {
    const c = controls as unknown as OrbitControlsImpl | null;
    let pos: number[] = [...VIEWS[view].pos], tgt: number[] = [...VIEWS[view].target];
    if (view === "detail") {
      const f = g.rings.find((r) => r.name === "footing") ?? g.rings.find((r) => r.name === "ringwall");
      const raft = g.rings.find((r) => r.name === "raft");
      const x = f ? (f.r_in + f.r_out) / 2 : (g.shell?.r ?? 10);
      const y = f ? f.y0 + 1 : raft ? raft.y1 : 0;
      pos = [x, y + 0.6, 7.5]; tgt = [x, y, 0];
    }
    camera.position.set(pos[0], pos[1], pos[2]);
    if (c) { c.target.set(tgt[0], tgt[1], tgt[2]); c.update(); } else camera.lookAt(tgt[0], tgt[1], tgt[2]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, nonce, controls]);
  return null;
}

const LAYERS = ["Tank shell", "Roof", "Liquid", "Foundation", "Reinforcement", "Anchors", "Soil & water table", "Dimensions"] as const;
type Layer = (typeof LAYERS)[number];

export default function TankModel({ g, status, statusNote }: { g: Geometry; status: PartStatus; statusNote: string }) {
  const [view, setView] = useState<View>("iso");
  const [nonce, setNonce] = useState(0);
  const [section, setSection] = useState(false);
  const [colourByStatus, setColourByStatus] = useState(true);
  const [show, setShow] = useState<Record<Layer, boolean>>({
    "Tank shell": true, Roof: true, Liquid: false, Foundation: true, Reinforcement: true, Anchors: true,
    "Soil & water table": false, Dimensions: true,
  });
  const labelRefs = useRef<(HTMLDivElement | null)[]>([]);
  const go = (v: View) => { setView(v); setNonce((n) => n + 1); if (v === "detail") setSection(true); };
  const ringColor = (r: Ring) => {
    if (colourByStatus) {
      if (r.name === "ringwall" && status.ringwall === "FAIL") return COL.fail;
      if ((r.name === "footing" || r.name === "raft") && status.footing === "FAIL") return COL.fail;
    }
    return COL[r.kind as keyof typeof COL] ?? COL.concrete;
  };
  const anchorItems = useMemo(() => (g.anchors?.positions ?? []).map(([x, z]) => [x, z] as [number, number]), [g.anchors]);
  const vertItems = useMemo(() => {
    const v = g.rebar?.vertical;
    if (!v) return [] as [number, number][];
    return v.faces.flatMap((f) => Array.from({ length: f.count }, (_, i) => {
      const a = (2 * Math.PI * i) / f.count; return [f.r * Math.cos(a), f.r * Math.sin(a)] as [number, number];
    }));
  }, [g.rebar]);
  const pileItems = useMemo(() => (g.piles?.positions ?? []).map(([x, z]) => [x, z] as [number, number]), [g.piles]);
  const soilR = g.ground?.extent_r ?? 25;
  const labels: Label[] = useMemo(() => {
    const out: Label[] = [];
    if (show.Dimensions) g.dims.forEach((d) => out.push({ key: d.label, text: d.label, style: "dim",
      at: [(d.a[0] + d.b[0]) / 2, (d.a[1] + d.b[1]) / 2, (d.a[2] + d.b[2]) / 2] }));
    if (show["Soil & water table"] && g.ground) {
      out.push({ key: "gwt", text: `GWT ${g.ground.gwt_y.toFixed(2)} m`, style: "gwt", at: [soilR * 0.75, g.ground.gwt_y, soilR * 0.35] });
      g.ground.layers.forEach((l, i) => out.push({ key: `soil${i}`, style: "soil", text: `${l.name}${l.compressible ? " (compressible)" : ""}`,
        at: [soilR * 0.8, (l.y0 + l.y1) / 2, soilR * 0.45] }));
    }
    return out;
  }, [g, show, soilR]);

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_15rem]">
      <div className="relative h-[640px] overflow-hidden rounded-md border border-line bg-gradient-to-b from-[#eef2f6] to-[#dfe5ec]">
        <Canvas shadows camera={{ position: [42, 26, 42], fov: 40, near: 0.2, far: 800 }} gl={{ antialias: true, localClippingEnabled: true }}>
          <ambientLight intensity={0.55} />
          <directionalLight position={[40, 60, 30]} intensity={1.1} castShadow shadow-bias={-0.0004} shadow-normalBias={0.06} shadow-mapSize={[2048, 2048]} />
          <directionalLight position={[-30, 20, -40]} intensity={0.35} />
          <OrbitControls makeDefault enableDamping dampingFactor={0.12} />
          <CameraRig view={view} g={g} nonce={nonce} />

          {show.Foundation && g.rings.map((r) => (
            <Lathe key={r.name} {...r} color={ringColor(r)} section={section} opacity={r.kind === "fill" ? 0.55 : 1} />
          ))}
          {show.Foundation && g.piles && g.piles.n > 0 && (
            <Instanced items={pileItems} dia={g.piles.dia} y0={g.piles.y_bottom} y1={g.piles.y_top}
              color={colourByStatus && status.piles === "FAIL" ? COL.fail : COL.concrete} section={section} />
          )}
          {show.Foundation && g.pad && (
            <Lathe {...g.pad} color={colourByStatus && status.ground === "FAIL" ? "#e2a49b" : COL.fill} opacity={0.45} section={section} seg={96} />
          )}
          {show["Tank shell"] && g.shell?.courses.map((c, i) => (
            <Surface key={c.n} r={g.shell!.r} y0={c.y0} y1={c.y1} color={i % 2 ? "#6b84a0" : COL.shell} section={section} />
          ))}
          {show["Tank shell"] && section && g.shell?.courses.map((c) => [1, -1].map((sg) => (
            <mesh key={`${c.n}${sg}`} position={[sg * (g.shell!.r + c.t_mm / 2000), (c.y0 + c.y1) / 2, 0.004]}>
              <planeGeometry args={[Math.max(c.t_mm / 1000, 0.02), c.y1 - c.y0]} />
              <meshBasicMaterial color="#1f2d3d" side={THREE.DoubleSide} />
            </mesh>
          )))}
          {show["Tank shell"] && g.bottom_plate && (
            <Lathe r_in={0} r_out={g.bottom_plate.r} y0={g.bottom_plate.y + 0.005} y1={g.bottom_plate.y + 0.005 + Math.max(g.bottom_plate.t, 0.012)} color={COL.shell} section={section} />
          )}
          {show.Roof && g.roof && g.roof.rise > 0 && <Roof r={g.roof.r} y={g.roof.y_base} rise={g.roof.rise} section={section} />}
          {show.Liquid && g.liquid && <Lathe r_in={0} r_out={g.liquid.r - 0.02} y0={g.liquid.y0 + 0.02} y1={g.liquid.y1} color={COL.liquid} opacity={0.3} section={section} />}
          {show.Anchors && g.anchors && g.anchors.n > 0 && (
            <Instanced items={anchorItems} dia={Math.max(g.anchors.dia!, 0.03)} y0={g.anchors.y_bottom!} y1={g.anchors.y_top!}
              color={colourByStatus && status.anchors === "FAIL" ? COL.fail : COL.anchor} section={section} />
          )}
          {show.Reinforcement && g.rebar && (
            <>
              {(g.rebar.hoops ?? []).map((h, i) => (
                <mesh key={i} position={[0, h.y, 0]} rotation={[Math.PI / 2, 0, 0]}>
                  <torusGeometry args={[h.r, Math.max(h.dia / 2, 0.006), 6, 160]} />
                  <meshStandardMaterial color={COL.hoop} clippingPlanes={section ? [CUT] : []} />
                </mesh>
              ))}
              {section && (g.rebar.hoops ?? []).flatMap((h, i) => [1, -1].map((sg) => (
                <mesh key={`d${i}${sg}`} position={[sg * h.r, h.y, 0.006]}>
                  <circleGeometry args={[Math.max(h.dia / 2, 0.012), 16]} />
                  <meshBasicMaterial color="#7a1d0c" side={THREE.DoubleSide} />
                </mesh>
              )))}
              {g.rebar.vertical && <Instanced items={vertItems} dia={Math.max(g.rebar.vertical.dia, 0.008)} y0={g.rebar.vertical.y0} y1={g.rebar.vertical.y1} color={COL.vert} section={section} />}
            </>
          )}
          {show["Soil & water table"] && g.ground && (
            <>
              {g.ground.layers.map((l, i) => (
                <Lathe key={i} r_in={0} r_out={soilR} y0={l.y0} y1={l.y1} color={l.compressible ? COL.soilComp : COL.soil} opacity={0.22} section={section} seg={64} />
              ))}
              <mesh position={[0, g.ground.gwt_y + 0.01, 0]} rotation={[-Math.PI / 2, 0, 0]}>
                <circleGeometry args={[soilR, 64]} />
                <meshBasicMaterial color={COL.gwt} transparent opacity={0.28} side={THREE.DoubleSide} depthWrite={false}
                  clippingPlanes={section ? [CUT] : []} />
              </mesh>
            </>
          )}
          {show.Dimensions && g.dims.map((d) => <Dim key={d.label} a={d.a} b={d.b} />)}
          <LabelProjector labels={labels} refs={labelRefs} />
          {!show["Soil & water table"] && !section && <gridHelper args={[120, 60, "#aab3bf", "#c9d0d8"]} position={[0, -0.001, 0]} />}
        </Canvas>
        <div className="pointer-events-none absolute inset-0 overflow-hidden">
          {labels.map((l, i) => (
            <div key={l.key} ref={(el) => { labelRefs.current[i] = el; }} style={{ position: "absolute", left: 0, top: 0, display: "none" }}
              className={`whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] shadow-sm ${l.style === "dim" ? "bg-white/90 font-mono text-accent" : l.style === "gwt" ? "bg-[#2f7fd8] font-mono text-white" : "bg-white/85 text-steel"}`}>
              {l.text}
            </div>
          ))}
        </div>
        <div className="pointer-events-none absolute left-3 top-3 rounded bg-white/85 px-2 py-1 text-[11px] text-steel">
          Drag to orbit · scroll to zoom · right-drag to pan
        </div>
      </div>

      <aside className="space-y-4 text-sm">
        <div>
          <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-nc">View</div>
          <div className="grid grid-cols-2 gap-1.5">
            {([["iso", "3D"], ["front", "Front"], ["top", "Top"], ["detail", "Edge detail"]] as [View, string][]).map(([k, l]) => (
              <button key={k} type="button" onClick={() => go(k)}
                className={`rounded border px-2 py-1.5 ${view === k ? "border-accent bg-[#eaf1f9] text-accent" : "border-line bg-white hover:border-steel"}`}>{l}</button>
            ))}
          </div>
          <label className="mt-2 flex items-center gap-2"><input type="checkbox" checked={section} onChange={(e) => setSection(e.target.checked)} className="h-4 w-4 accent-[#1d4e89]" />Section through centre</label>
        </div>
        <div>
          <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-nc">Show</div>
          {LAYERS.map((l) => (
            <label key={l} className="flex items-center gap-2 py-0.5">
              <input type="checkbox" checked={show[l]} onChange={(e) => setShow({ ...show, [l]: e.target.checked })} className="h-4 w-4 accent-[#1d4e89]" />{l}
            </label>
          ))}
        </div>
        <div>
          <label className="flex items-center gap-2"><input type="checkbox" checked={colourByStatus} onChange={(e) => setColourByStatus(e.target.checked)} className="h-4 w-4 accent-[#d23b2b]" />Colour failing parts red</label>
          <p className="mt-1 text-xs text-steel">{statusNote}</p>
        </div>
        {g.levels && (
          <div>
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-nc">Levels (m, FGL = 0)</div>
            <table className="w-full text-xs">
              <tbody>{Object.entries(g.levels).map(([k, v]) => (
                <tr key={k} className="border-t border-line"><td className="py-1 text-steel">{k}</td><td className="num py-1 text-right">{v >= 0 ? "+" : ""}{v.toFixed(3)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
        {g.missing.length > 0 && (
          <div className="rounded border border-line bg-nc-bg p-2 text-xs text-steel">
            <b className="text-ink">Not drawn (input missing):</b>
            <ul className="mt-1 list-disc pl-4">{g.missing.map((m) => <li key={m.part}>{m.part}: {m.inputs.join(", ")}</li>)}</ul>
          </div>
        )}
      </aside>
    </div>
  );
}
