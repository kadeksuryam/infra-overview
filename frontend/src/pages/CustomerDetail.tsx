import { Link, useParams } from "react-router-dom";

import { useCustomer } from "@/api/queries";
import { ProviderBadge } from "@/components/ProviderBadge";
import { StatusDot } from "@/components/StatusDot";
import { formatCost } from "@/lib/format";

export function CustomerDetailPage() {
  const { slug } = useParams();
  const customer = useCustomer(slug);

  if (customer.isLoading) return <div className="text-muted">Loading…</div>;
  if (customer.error) return <div className="text-red">Customer not found</div>;
  const c = customer.data!;

  const stats = c.projects.reduce(
    (acc, p) => {
      acc.servers += p.servers.length;
      acc.running += p.servers.filter((s) => s.status === "running").length;
      acc.down += p.servers.filter((s) => s.status === "off").length;
      return acc;
    },
    { servers: 0, running: 0, down: 0 },
  );

  return (
    <div className="space-y-6">
      <nav className="text-sm text-muted">
        <Link to="/" className="hover:text-text">
          Dashboard
        </Link>{" "}
        / {c.name}
      </nav>

      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        <Stat label="Projects" value={c.projects.length} />
        <Stat label="Servers" value={stats.servers} />
        <Stat label="Running" value={stats.running} accent />
        <Stat label="Down" value={stats.down} />
        <Stat label="Monthly Cost" value={formatCost(c.total_cost_monthly_eur)} />
      </div>

      {c.projects.map((p) => (
        <section key={p.name} className="rounded-lg border border-border bg-surface">
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <h2 className="font-semibold">{p.name}</h2>
            <span className="text-sm text-muted">
              {p.servers.length} servers · {formatCost(p.total_cost_monthly_eur)}
            </span>
          </div>
          {p.servers.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-muted bg-bg">
                  <tr>
                    <th className="px-3 py-2 text-left">Hostname</th>
                    <th className="px-3 py-2 text-left">Status</th>
                    <th className="px-3 py-2 text-left">Provider</th>
                    <th className="px-3 py-2 text-left">Type</th>
                    <th className="px-3 py-2 text-right">Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {p.servers.map((s) => (
                    <tr key={s.hostname} className="border-t border-border">
                      <td className="px-3 py-2">
                        <Link
                          to={`/server/${s.hostname}`}
                          className="text-text hover:text-accent"
                        >
                          {s.hostname}
                        </Link>
                      </td>
                      <td className="px-3 py-2">
                        <StatusDot status={s.status} />
                      </td>
                      <td className="px-3 py-2"><ProviderBadge provider={s.provider} /></td>
                      <td className="px-3 py-2 text-muted">{s.server_type ?? "—"}</td>
                      <td className="px-3 py-2 text-right">
                        {formatCost(s.cost_monthly_eur)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="px-4 py-6 text-sm text-muted">No servers in this project.</div>
          )}
          {p.resources.length > 0 && (
            <div className="border-t border-border px-4 py-3">
              <div className="text-xs uppercase text-muted mb-2">Resources</div>
              <ul className="text-sm space-y-1">
                {p.resources.map((r) => (
                  <li key={`${r.type}:${r.name}`} className="flex justify-between">
                    <span>
                      <span className="text-muted">{r.type}</span> · {r.name}
                      {r.provider ? (
                        <span className="text-muted"> · {r.provider}</span>
                      ) : null}
                    </span>
                    <span className="text-muted">{formatCost(r.cost_monthly_eur)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {p.external_services.length > 0 && (
            <div className="border-t border-border px-4 py-3">
              <div className="text-xs uppercase text-muted mb-2">External Services</div>
              <ul className="text-sm space-y-1">
                {p.external_services.map((es) => (
                  <li key={es.name} className="flex justify-between">
                    <span>
                      <span className="text-muted">{es.platform}</span> · {es.name}
                    </span>
                    <span className="text-muted">{formatCost(es.cost_monthly_eur)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      ))}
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
