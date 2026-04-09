/** Colored status dot — port of the legacy `status_dot()` Jinja macro. */
import clsx from "clsx";

const COLOR_MAP: Record<string, string> = {
  running: "bg-green",
  up: "bg-green",
  ok: "bg-green",
  off: "bg-red",
  down: "bg-red",
  error: "bg-red",
  unknown: "bg-yellow",
  pending: "bg-yellow",
  degraded: "bg-yellow",
  maintenance: "bg-accent",
};

export function StatusDot({ status }: { status: string }) {
  const color = COLOR_MAP[status] ?? "bg-border";
  return (
    <span className="inline-flex items-center gap-1.5 text-sm">
      <span className={clsx("inline-block h-2 w-2 rounded-full", color)} />
      <span>{status}</span>
    </span>
  );
}
