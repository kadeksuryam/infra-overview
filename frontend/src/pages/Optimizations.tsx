import { useState } from "react";
import { Link } from "react-router-dom";

import { useOptimizations } from "@/api/queries";
import { formatCost } from "@/lib/format";

const FILTERS = [
  { value: "", label: "All" },
  { value: "downgrade", label: "Downgrade" },
  { value: "upgrade", label: "Upgrade" },
  { value: "resize_disk", label: "Disk" },
];

export function OptimizationsPage() {
  const [filter, setFilter] = useState<string>("");
  const opts = useOptimizations(filter ? { type: filter } : {});

  const items = opts.data?.items ?? [];
  const totalSavings = items
    .filter((s) => s.savings_monthly && s.savings_monthly > 0)
    .reduce((acc, s) => acc + (s.savings_monthly ?? 0), 0);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <Stat label="Suggestions" value={items.length} />
        <Stat label="Potential savings" value={formatCost(totalSavings)} accent />
      </div>

      <div className="flex gap-2">
        {FILTERS.map((f) => (
          <button
            key={f.value}
            onClick={() => setFilter(f.value)}
            className={
              "rounded-full border px-3 py-1 text-sm " +
              (filter === f.value
                ? "border-accent text-accent bg-accent/10"
                : "border-border text-muted hover:text-text")
            }
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="space-y-2">
        {items.map((s, i) => (
          <Link
            key={i}
            to={`/server/${s.server_hostname}`}
            className="block rounded-lg border border-border bg-surface p-4 hover:border-accent"
          >
            <div className="flex items-center justify-between mb-1">
              <div className="font-semibold">{s.server_hostname}</div>
              <span
                className={
                  "text-xs uppercase rounded px-2 py-0.5 " +
                  (s.severity === "warning"
                    ? "bg-yellow/20 text-yellow"
                    : s.severity === "critical"
                      ? "bg-red/20 text-red"
                      : "bg-accent/20 text-accent")
                }
              >
                {s.type}
              </span>
            </div>
            <div className="text-sm text-muted">{s.reason}</div>
            <div className="text-sm mt-1">
              {s.current_type ?? "—"} → {s.suggested_type ?? "—"} ·{" "}
              {s.savings_monthly && s.savings_monthly > 0 ? (
                <span className="text-green">
                  Save {formatCost(s.savings_monthly)}
                </span>
              ) : s.savings_monthly && s.savings_monthly < 0 ? (
                <span className="text-yellow">
                  +{formatCost(Math.abs(s.savings_monthly))}
                </span>
              ) : (
                <span className="text-muted">—</span>
              )}
            </div>
          </Link>
        ))}
        {items.length === 0 && !opts.isLoading && (
          <div className="text-muted text-sm">No optimization suggestions.</div>
        )}
      </div>
    </div>
  );
}

function Stat({
  label,
  value,
  accent,
}: {
  label: string;
  value: string | number;
  accent?: boolean;
}) {
  return (
    <div className="rounded-lg border border-border bg-surface p-4">
      <div className="text-xs uppercase text-muted">{label}</div>
      <div className={"text-2xl font-semibold mt-1 " + (accent ? "text-green" : "")}>
        {value}
      </div>
    </div>
  );
}
