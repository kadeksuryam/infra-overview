import { Link, useParams } from "react-router-dom";

import { useServer } from "@/api/queries";
import { Gauge } from "@/components/Gauge";
import { ProviderBadge } from "@/components/ProviderBadge";
import { StatusDot } from "@/components/StatusDot";
import { formatBytes, formatCost, formatUptime } from "@/lib/format";

export function ServerDetailPage() {
  const { hostname } = useParams();
  const server = useServer(hostname);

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
          <div className="flex items-center gap-3">
            {s.grafana_url && (
              <a
                href={`${s.grafana_url}/d/${s.grafana_dashboard_uid}?var-instance=${s.ip_private ?? s.ip_public ?? s.hostname}`}
                target="_blank"
                rel="noopener noreferrer"
                className="text-sm rounded border border-border px-2 py-1 hover:bg-bg"
              >
                Open in Grafana
              </a>
            )}
            <StatusDot status={s.status} />
          </div>
        </div>
        <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-2 text-sm">
          <div>
            <dt className="text-xs uppercase text-muted">Provider</dt>
            <dd className="mt-0.5"><ProviderBadge provider={s.provider} /></dd>
          </div>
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

      {s.optimization && (
        <section className="rounded-lg border border-yellow/40 bg-yellow/5 p-4">
          <h2 className="font-semibold mb-2 text-yellow">
            Optimization suggestion
          </h2>
          <div className="text-sm">{s.optimization.reason}</div>
          <div className="text-sm mt-2">
            <span className="text-muted">{s.optimization.type}: </span>
            {s.optimization.current_type ?? "—"} →{" "}
            {s.optimization.suggested_type ?? "—"}
            {s.optimization.savings_monthly && s.optimization.savings_monthly > 0 && (
              <span className="text-green ml-2">
                Save {formatCost(s.optimization.savings_monthly)}
              </span>
            )}
          </div>
        </section>
      )}

      {s.utilization && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Historical utilization</h2>
          <table className="w-full text-sm">
            <thead className="text-muted">
              <tr>
                <th className="text-left py-1">Metric</th>
                <th className="text-right py-1">7d avg</th>
                <th className="text-right py-1">7d peak</th>
                <th className="text-right py-1">30d avg</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-t border-border">
                <td className="py-1">CPU</td>
                <td className="text-right py-1">{fmtPct(s.utilization.cpu_avg_7d)}</td>
                <td className="text-right py-1">{fmtPct(s.utilization.cpu_peak_7d)}</td>
                <td className="text-right py-1">{fmtPct(s.utilization.cpu_avg_30d)}</td>
              </tr>
              <tr className="border-t border-border">
                <td className="py-1">RAM</td>
                <td className="text-right py-1">{fmtPct(s.utilization.ram_avg_7d)}</td>
                <td className="text-right py-1">{fmtPct(s.utilization.ram_peak_7d)}</td>
                <td className="text-right py-1">{fmtPct(s.utilization.ram_avg_30d)}</td>
              </tr>
            </tbody>
          </table>
          {s.utilization.data_available_days != null && (
            <div className="text-xs text-muted mt-2">
              Based on ~{s.utilization.data_available_days} days of data
            </div>
          )}
        </section>
      )}

      {m && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Current system metrics</h2>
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

      {s.uptime_data.length > 0 && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Uptime</h2>
          <table className="w-full text-sm">
            <thead className="text-muted">
              <tr>
                <th className="text-left py-1">Check</th>
                <th className="text-right py-1">24h</th>
                <th className="text-right py-1">7d</th>
                <th className="text-right py-1">30d</th>
              </tr>
            </thead>
            <tbody>
              {s.uptime_data.map((u) => (
                <tr key={u.check_name} className="border-t border-border">
                  <td className="py-1 font-mono">{u.check_name}</td>
                  <td className="text-right py-1">{fmtPct(u.uptime_24h)}</td>
                  <td className="text-right py-1">{fmtPct(u.uptime_7d)}</td>
                  <td className="text-right py-1">{fmtPct(u.uptime_30d)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {s.recent_incidents.length > 0 && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Recent incidents</h2>
          <ul className="text-sm space-y-2">
            {s.recent_incidents.map((inc) => (
              <li
                key={inc.id}
                className="flex items-center justify-between border-b border-border last:border-0 pb-2 last:pb-0"
              >
                <div>
                  <div className="font-mono">{inc.check_name}</div>
                  <div className="text-xs text-muted">
                    {new Date(inc.started_at).toLocaleString()}
                    {inc.ended_at && (
                      <>
                        {" "}
                        →{" "}
                        {new Date(inc.ended_at).toLocaleString()}
                      </>
                    )}
                    {inc.duration_seconds != null && (
                      <> · {Math.floor(inc.duration_seconds / 60)}m</>
                    )}
                  </div>
                </div>
                <StatusDot status={inc.ended_at ? "ok" : inc.incident_status} />
              </li>
            ))}
          </ul>
        </section>
      )}

      {s.trends.length > 0 && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Trends (12-week forecast)</h2>
          {s.trends_updated_at && (
            <div className="text-xs text-muted mb-2">
              Updated {new Date(s.trends_updated_at).toLocaleString()}
            </div>
          )}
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
              {s.trends.map((t) => (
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

      {s.resources.length > 0 && (
        <section className="rounded-lg border border-border bg-surface p-4">
          <h2 className="font-semibold mb-3">Attached resources</h2>
          <ul className="text-sm space-y-1">
            {s.resources.map((r) => (
              <li key={`${r.type}:${r.name}`} className="flex items-center justify-between">
                <span>
                  <span className="text-muted">{r.type}</span> · {r.name}
                </span>
                <span className="text-muted">{formatCost(r.cost_monthly_eur)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function fmtPct(v: number | null | undefined): string {
  return v == null ? "—" : `${v.toFixed(1)}%`;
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
