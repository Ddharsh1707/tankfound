import type { Check, Geometry } from "./types";

/** Parts of the 3D model each design check is about (ids as used by Cutaway3D). */
export function partsForCheck(id: string, g: Geometry): string[] {
  const rings = new Set(g.rings.map((r) => r.name));
  const main = rings.has("ringwall") ? "ring:ringwall" : rings.has("raft") ? "ring:raft" : null;
  const soil = (g.ground?.layers ?? []).map((_, i) => `soil:${i}`);
  const ground = g.ground?.improved ? ["improved", ...soil] : soil;
  const under = rings.has("footing") ? "ring:footing" : main;
  const p = (xs: (string | null)[]) => xs.filter((x): x is string => !!x);
  if (id.startsWith("BRG-PAD")) return p(["ring:tank pad fill", ...soil.slice(0, 1)]);
  if (id.startsWith("BRG-RW")) return p([under, ...(g.ground?.improved ? ["improved"] : soil.slice(0, 1))]);
  if (id === "BRG-SBC-SUPPORT") return p(g.ground?.improved ? ["improved"] : soil.slice(0, 1));
  if (id.startsWith("RAFT-FLEX-BOT")) return p(["raftB", "ring:raft"]);
  if (id.startsWith("RAFT-FLEX-TOP")) return p(["raftT", "ring:raft"]);
  if (id.startsWith("RAFT-BRG")) return p(["ring:raft", ...(g.ground?.improved ? ["improved"] : soil.slice(0, 1))]);
  if (id.startsWith("RAFT")) return p(["ring:raft"]);
  if (id === "FTG-FLEX") return p(["ftg", "ring:footing"]);
  if (id.startsWith("FTG")) return p(["ring:footing"]);
  if (id.startsWith("RW-HOOP") || id === "RW-HORZ") return p(["hoops", "ring:ringwall"]);
  if (id === "RW-VERT") return p(["vert", "ring:ringwall"]);
  if (id.startsWith("RW")) return p(["ring:ringwall"]);
  if (id === "ANCH-CONC" || id === "ANCH-INT") return p(["anchors", main]);
  if (id.startsWith("ANCH") || id === "OVT-ANCH" || id === "UPL-GLOBAL") return p(["anchors"]);
  if (id.startsWith("UPL") || id === "WIND-OT" || id === "WIND-SLIDE") return p([under, main]);
  if (id.startsWith("SEIS-SLIDE")) return p(["bottom"]);
  if (id.startsWith("SET") || id.startsWith("SITE")) return p(ground);
  if (id.startsWith("PILE")) return p(["piles"]);
  return [];
}

/** part id -> failing checks on it */
export function failingParts(checks: Check[] | undefined, g: Geometry): Record<string, Check[]> {
  const out: Record<string, Check[]> = {};
  for (const c of checks ?? []) {
    if (c.status !== "FAIL") continue;
    for (const pid of partsForCheck(c.check_id, g)) (out[pid] ??= []).push(c);
  }
  return out;
}
