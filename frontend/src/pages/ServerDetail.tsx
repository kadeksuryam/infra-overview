import { Link, useParams } from "react-router-dom";

import { useServer, useTrends } from "@/api/queries";
import { Gauge } from "@/components/Gauge";
import { StatusDot } from "@/components/StatusDot";
import { formatBytes, formatCost, formatUptime } from "@/lib/format";

export function ServerDetailPage() {
  const { hostname } = useParams();
  const server = useServer(hostname);
  const trends = useTrends(hostname);

  if (server.isLoading) return <div className="text-muted">Loading…</div>;
  if (server.error) return <div className="text-red">Server not found</div>;
  const s = server.data!;
  const m = s.metrics;

  return (
    <div className="space-y-6">
      <nav className="text-sm text-muted">
        <Link to="/" className="hover:text-text">
          Dashboard
        </Link>{" "}
        /{" "}
        <Link to={`/customer/${s.customer}`} className="hover:text-text">
          {s.customer}
        </Link>{" "}
        / {s.hostname}
      </nav>

      <section className="rounded-lg border border-border bg-surface p-4">
        <div className="flex items-baseline justify-between mb-3">
          <h1 className="text-xl font-semibold">{s.hostname}</h1>
          <StatusDot status={s.status} />
        </div>
        <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-2 text-sm">
          <Field label="Provider" value={s.provider} />
          <Field label="Type" value={s.server_type} />
          <Field label="Cost" value={formatCost(s.cost_monthly_eur)} />
          <Field label="CPU" value={s.cpu_cores ? `${s.cpu_cores} cores` : "—"} />
          <Field label="RAM" value={s.ram_gb ? `${s.ram_gb} GB` : "—"} />
          <Field label="Disk" value={s.disk_gb ? `${s.disk_gb} GB` : "—"} />
          <Field label="Public IP" value={s.ip_public ?? "—"} />
          <Field label="Private IP" value={s.ip_private ?? "—"} />
          <Field label="WireGuard" value={s.ip_wireguard ?? "—"} />
          <Field label="Location" value={s.location_city ?? s.location ?? "—"} />
          <Field label="Project" value={s.project ?? "—"} />
          <Field label="Environment" value={s.environment ?? "—"} />
        </dl>
      </section>

      {m && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">System metrics</h2>
          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
            <MetricRow
              label="CPU"
              value={m.cpu_usage_percent != null ? `${m.cpu_usage_percent}%` : "—"}
              percent={m.cpu_usage_percent}
            />
            <MetricRow
              label="Memory"
              value={
                m.memory_usage_percent != null
                  ? `${m.memory_usage_percent}% (${formatBytes(m.memory_used_bytes)})`
                  : "—"
              }
              percent={m.memory_usage_percent}
            />
            <Field label="Uptime" value={formatUptime(m.uptime_seconds)} />
            <Field
              label="Load"
              value={
                m.load_1m != null
                  ? `${m.load_1m.toFixed(2)} / ${m.load_5m?.toFixed(2)} / ${m.load_15m?.toFixed(2)}`
                  : "—"
              }
            />
          </dl>
          {m.disks.length > 0 && (
            <div className="mt-4">
              <div className="text-xs uppercase text-muted mb-2">Disks</div>
              <ul className="space-y-1 text-sm">
                {m.disks.map((d) => (
                  <li key={d.mountpoint} className="flex items-center gap-2">
                    <span className="font-mono w-32 truncate">{d.mountpoint}</span>
                    <Gauge percent={d.usage_percent} />
                    <span className="text-muted">
                      {d.usage_percent.toFixed(0)}% of {formatBytes(d.total_bytes)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {s.health_checks.length > 0 && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Health checks</h2>
          <ul className="text-sm space-y-1">
            {s.health_checks.map((hc, i) => (
              <li key={i} className="flex items-center justify-between">
                <span>{hc.name}</span>
                <span className="flex items-center gap-2">
                  {hc.response_time_ms != null && (
                    <span className="text-muted">{hc.response_time_ms}ms</span>
                  )}
                  <StatusDot status={hc.status} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {trends.data && trends.data.items.length > 0 && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Trends (12-week forecast)</h2>
          <table className="w-full text-sm">
            <thead className="text-muted">
              <tr>
                <th className="text-left py-1">Metric</th>
                <th className="text-right py-1">Now</th>
                <th className="text-right py-1">+4w</th>
                <th className="text-right py-1">+12w</th>
                <th className="text-right py-1">R²</th>
                <th className="text-right py-1">Alert</th>
              </tr>
            </thead>
            <tbody>
              {trends.data.items.map((t) => (
                <tr key={t.metric} className="border-t border-border">
                  <td className="py-1">{t.metric}</td>
                  <td className="text-right py-1">{t.current_value}%</td>
                  <td className="text-right py-1">{t.predicted_4w}%</td>
                  <td className="text-right py-1">{t.predicted_12w}%</td>
                  <td className="text-right py-1">{t.r_squared.toFixed(2)}</td>
                  <td className="text-right py-1">
                    {t.alert ? <span className="text-yellow">{t.alert}</span> : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {s.containers.length > 0 && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Containers</h2>
          <ul className="text-sm space-y-1">
            {s.containers.map((c) => (
              <li key={c.name} className="flex items-center justify-between">
                <span>
                  <span className="font-mono">{c.name}</span>{" "}
                  <span className="text-muted">{c.image}</span>
                </span>
                <StatusDot status={c.status} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Field({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div>
      <dt className="text-xs uppercase text-muted">{label}</dt>
      <dd className="mt-0.5">{value ?? "—"}</dd>
    </div>
  );
}

function MetricRow({
  label,
  value,
  percent,
}: {
  label: string;
  value: string;
  percent: number | null | undefined;
}) {
  return (
    <div className="flex items-center gap-3">
      <span className="text-xs uppercase text-muted w-24">{label}</span>
      <Gauge percent={percent} />
      <span className="text-sm">{value}</span>
    </div>
  );
}
