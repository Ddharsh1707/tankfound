/* Entry for the hosted build: the same app as frontend/app/page.tsx, engine in the browser. */
import { createRoot } from "react-dom/client";
import Home from "../app/page";

type Snap = Parameters<typeof Home>[0] extends infer T ? (T extends { initial?: infer S } ? S : never) : never;
type Hot = { ready?: (f: (d: Snap) => void) => void; data?: Snap };

const root = createRoot(document.getElementById("root")!);
const start = (data?: Snap) => root.render(<Home initial={data ?? undefined} />);
const hot = (window as unknown as { claude?: { hot?: Hot } }).claude?.hot;
if (hot?.ready) hot.ready(start); else start(hot?.data);
