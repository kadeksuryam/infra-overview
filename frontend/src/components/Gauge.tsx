/** Inline percentage gauge — direct port of the legacy `gauge()` Jinja macro. */
import clsx from "clsx";

interface GaugeProps {
  percent: number | null | undefined;
  className?: string;
}

export function Gauge({ percent, className }: GaugeProps) {
  const value = Math.max(0, Math.min(100, percent ?? 0));
  const color =
    value >= 90 ? "bg-red" : value >= 70 ? "bg-yellow" : "bg-green";
  return (
    <div
      className={clsx(
        "inline-block h-2 w-24 rounded-full bg-border overflow-hidden",
        className,
      )}
      role="progressbar"
      aria-valuenow={Math.round(value)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <div className={clsx("h-full", color)} style={{ width: `${value}%` }} />
    </div>
  );
}
