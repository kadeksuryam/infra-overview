import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useCustomers, useProviders, useServers } from "@/api/queries";
import { Button } from "@/components/Button";
import { ProviderBadge } from "@/components/ProviderBadge";
import { StatusDot } from "@/components/StatusDot";
import { formatCost } from "@/lib/format";

type GroupMode = "customer" | "provider";

export function DashboardPage() {
  const [params, setParams] = useSearchParams();
  const group: GroupMode = params.get("group") === "provider" ? "provider" : "customer";
  const customers = useCustomers();
  const providers = useProviders();
  const servers = useServers();
  const [filter, setFilter] = useState("");

  const totals = useMemo(() => {
    const items = customers.data?.items ?? [];
    return {
      customer_count: items.length,
      server_count: items.reduce((acc, c) => acc + c.server_count, 0),
      running_count: items.reduce((acc, c) => acc + c.running_count, 0),
      total_cost: items.reduce((acc, c) => acc + (c.total_cost_monthly_eur ?? 0), 0),
    };
  }, [customers.data]);

  const filteredCustomers = useMemo(() => {
    const items = customers.data?.items ?? [];
    if (!filter) return items;
    const q = filter.toLowerCase();
    return items.filter(
      (c) => c.name.toLowerCase().includes(q) || c.slug.toLowerCase().includes(q),
    );
  }, [customers.data, filter]);

  const serversByProvider = useMemo(() => {
    const items = servers.data?.items ?? [];
    const out: Record<string, typeof items> = {};
    for (const s of items) {
      (out[s.provider] ??= []).push(s);
    }
    return out;
  }, [servers.data]);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <Stat label="Customers" value={totals.customer_count} />
        <Stat label="Servers" value={totals.server_count} />
        <Stat label="Running" value={totals.running_count} accent />
        <Stat label="Monthly Cost" value={formatCost(totals.total_cost)} />
      </div>

      <div className="flex items-center gap-3">
        <div className="inline-flex gap-1 rounded border border-border p-1 bg-surface w-fit">
          {(["customer", "provider"] as GroupMode[]).map((g) => (
            <button
              key={g}
              onClick={() => setParams((sp) => {
                const next = new URLSearchParams(sp);
                next.set("group", g);
                return next;
              })}
              className={
                "px-4 py-1.5 text-[0.8125rem] font-medium rounded transition-all duration-150 border " +
                (group === g
                  ? "bg-bg border-border text-text"
                  : "border-transparent text-muted hover:text-text")
              }
            >
              {g === "customer" ? "By Customer" : "By Provider"}
            </button>
          ))}
        </div>
        <input
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Filter…"
          className="ml-auto rounded border border-border bg-surface px-2.5 py-1.5 text-[0.8125rem] text-text focus:outline-none focus:border-accent transition-colors duration-150"
        />
        <Button
          onClick={() => {
            window.location.href = "/api/v1/servers/export";
          }}
          title="Download all servers as CSV"
        >
          Export CSV
        </Button>
      </div>

      {customers.isLoading ? (
        <div className="text-muted">Loading…</div>
      ) : group === "customer" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {filteredCustomers.map((c) => (
            <Link
              key={c.slug}
              to={`/customer/${c.slug}`}
              className="block rounded border border-border bg-surface p-5 hover:border-accent transition-all duration-150 cursor-pointer"
            >
              <div className="flex justify-between items-start mb-2">
                <div className="font-semibold text-text">{c.name}</div>
                <span className="text-sm text-muted">{c.slug}</span>
              </div>
              <div className="text-sm text-muted">
                {c.server_count} servers · {c.running_count} running
              </div>
              <div className="text-sm text-muted mt-1">
                {formatCost(c.total_cost_monthly_eur)}
              </div>
              <div className="flex flex-wrap gap-1 mt-2">
                {c.providers.map((p) => (
                  <ProviderBadge key={p} provider={p} />
                ))}
              </div>
            </Link>
          ))}
        </div>
      ) : (
        <div className="space-y-4">
          {(providers.data ?? []).map((p) => {
            const hosts = serversByProvider[p.provider] ?? [];
            return (
              <section
                key={p.provider}
                className="rounded-lg border border-border bg-surface"
              >
                <div className="flex items-center justify-between border-b border-border px-4 py-3">
                  <h2 className="font-semibold flex items-center gap-2">
                    <ProviderBadge provider={p.provider} />
                  </h2>
                  <span className="text-sm text-muted">
                    {p.server_count} servers · {p.resource_count} resources
                  </span>
                </div>
                {hosts.length > 0 ? (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead className="text-muted bg-bg">
                        <tr>
                          <th className="px-3 py-2 text-left">Hostname</th>
                          <th className="px-3 py-2 text-left">Customer</th>
                          <th className="px-3 py-2 text-left">Status</th>
                          <th className="px-3 py-2 text-left">Type</th>
                          <th className="px-3 py-2 text-right">Cost</th>
                        </tr>
                      </thead>
                      <tbody>
                        {hosts.map((s) => (
                          <tr key={s.hostname} className="border-t border-border">
                            <td className="px-3 py-2">
                              <Link
                                to={`/server/${s.hostname}`}
                                className="text-text hover:text-accent"
                              >
                                {s.hostname}
                              </Link>
                            </td>
                            <td className="px-3 py-2 text-muted">{s.customer}</td>
                            <td className="px-3 py-2">
                              <StatusDot status={s.status} />
                            </td>
                            <td className="px-3 py-2 text-muted">
                              {s.server_type ?? "—"}
                            </td>
                            <td className="px-3 py-2 text-right">
                              {formatCost(s.cost_monthly_eur)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="px-4 py-6 text-sm text-muted">
                    {p.resource_count > 0
                      ? `${p.resource_count} resource(s), no servers`
                      : "No servers under this provider"}
                  </div>
                )}
              </section>
            );
          })}
          {(providers.data ?? []).length === 0 && (
            <div className="rounded-lg border border-border bg-surface px-4 py-6 text-sm text-muted">
              No providers configured yet.
            </div>
          )}
        </div>
      )}

      {servers.data && servers.data.items.some((s) => s.status === "off") && (
        <DownServersBanner
          servers={servers.data.items.filter((s) => s.status === "off")}
        />
      )}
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
      <div className="text-xs uppercase text-muted tracking-wider">{label}</div>
      <div
        className={
          "text-2xl font-semibold mt-1 " + (accent ? "text-green" : "text-text")
        }
      >
        {value}
      </div>
    </div>
  );
}

function DownServersBanner({ servers }: { servers: { hostname: string; customer: string }[] }) {
  return (
    <div className="rounded-lg border border-red bg-red/10 p-4">
      <div className="font-semibold text-red mb-2">{servers.length} down server(s)</div>
      <ul className="text-sm space-y-1">
        {servers.slice(0, 5).map((s) => (
          <li key={s.hostname}>
            <Link to={`/server/${s.hostname}`} className="text-text">
              {s.hostname}
            </Link>{" "}
            <span className="text-muted">— {s.customer}</span>
            <StatusDot status="down" />
          </li>
        ))}
      </ul>
    </div>
  );
}
