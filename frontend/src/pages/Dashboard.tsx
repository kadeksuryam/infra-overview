import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useCustomers, useProviders, useServers } from "@/api/queries";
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

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <Stat label="Customers" value={totals.customer_count} />
        <Stat label="Servers" value={totals.server_count} />
        <Stat label="Running" value={totals.running_count} accent />
        <Stat label="Monthly Cost" value={formatCost(totals.total_cost)} />
      </div>

      <div className="flex items-center gap-3">
        <div className="inline-flex rounded-lg border border-border p-0.5 bg-surface">
          {(["customer", "provider"] as GroupMode[]).map((g) => (
            <button
              key={g}
              onClick={() => setParams((sp) => {
                const next = new URLSearchParams(sp);
                next.set("group", g);
                return next;
              })}
              className={
                "px-3 py-1 text-sm rounded " +
                (group === g ? "bg-accent text-white" : "text-muted hover:text-text")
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
          className="ml-auto rounded border border-border bg-bg px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-accent"
        />
      </div>

      {customers.isLoading ? (
        <div className="text-muted">Loading…</div>
      ) : group === "customer" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {filteredCustomers.map((c) => (
            <Link
              key={c.slug}
              to={`/customer/${c.slug}`}
              className="rounded-lg border border-border bg-surface p-4 hover:border-accent transition"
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
                  <span
                    key={p}
                    className="text-xs rounded bg-bg px-1.5 py-0.5 text-muted border border-border"
                  >
                    {p}
                  </span>
                ))}
              </div>
            </Link>
          ))}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-border bg-surface">
          <table className="w-full text-sm">
            <thead className="bg-bg text-muted">
              <tr>
                <th className="px-3 py-2 text-left">Provider</th>
                <th className="px-3 py-2 text-right">Servers</th>
                <th className="px-3 py-2 text-right">Resources</th>
              </tr>
            </thead>
            <tbody>
              {(providers.data ?? []).map((p) => (
                <tr key={p.provider} className="border-t border-border">
                  <td className="px-3 py-2">{p.provider}</td>
                  <td className="px-3 py-2 text-right">{p.server_count}</td>
                  <td className="px-3 py-2 text-right">{p.resource_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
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
