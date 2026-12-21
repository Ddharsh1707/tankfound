import type { Status } from "@/lib/types";

const STYLE: Record<Status, { bg: string; fg: string; label: string }> = {
  PASS: { bg: "bg-pass-bg", fg: "text-pass", label: "PASS" },
  FAIL: { bg: "bg-fail-bg", fg: "text-fail", label: "FAIL" },
  REVIEW: { bg: "bg-review-bg", fg: "text-review", label: "REVIEW" },
  NOT_CHECKED: { bg: "bg-nc-bg", fg: "text-nc", label: "NOT CHECKED" },
};

export function StatusChip({ status }: { status: Status }) {
  const s = STYLE[status];
  return (
    <span className={`inline-flex min-w-[6.5rem] justify-center rounded px-2 py-0.5 text-[11px] font-semibold tracking-wider ${s.bg} ${s.fg}`}>
      {s.label}
    </span>
  );
}

export const STATUS_HELP: Record<Status, string> = {
  PASS: "Passes, with every input and code clause verified",
  FAIL: "Fails on the numbers",
  REVIEW: "Passes on the numbers; engineer review needed (unverified input or clause)",
  NOT_CHECKED: "Input missing or module not built yet",
};

export function fmt(x: number | null | undefined, unit = ""): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  const a = Math.abs(x);
  const s = a >= 1000 ? x.toLocaleString("en-IN", { maximumFractionDigits: 0 })
    : a >= 10 ? x.toFixed(1) : a >= 1 ? x.toFixed(2) : x.toFixed(3);
  return unit && unit !== "-" ? `${s} ${unit}` : s;
}

export function Button({ children, onClick, kind = "primary", disabled, title }: {
  children: React.ReactNode; onClick?: () => void; kind?: "primary" | "secondary" | "ghost"; disabled?: boolean; title?: string;
}) {
  const k = {
    primary: "bg-accent text-white hover:bg-[#163d6c]",
    secondary: "border border-line bg-white text-ink hover:bg-paper",
    ghost: "text-accent hover:underline",
  }[kind];
  return (
    <button type="button" title={title} disabled={disabled} onClick={onClick}
      className={`rounded px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${k}`}>
      {children}
    </button>
  );
}

export function Card({ title, children, right }: { title?: React.ReactNode; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <section className="rounded-md border border-line bg-white">
      {title && (
        <header className="flex items-center justify-between border-b border-line px-4 py-2.5">
          <h3 className="text-sm font-semibold text-steel">{title}</h3>
          {right}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}
