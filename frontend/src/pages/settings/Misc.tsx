/**
 * The remaining 4 settings tabs (StaticHosts, ExternalServices, ServerTypes,
 * CostOverrides) live here together. They're all simple table + form pairs;
 * a single file keeps the boilerplate manageable.
 */
import { useState } from "react";

import {
  useAdminExternalServices,
  useAdminStaticHosts,
  useCostOverrides,
  useCreateExternalService,
  useCreateStaticHost,
  useDeleteCostOverride,
  useDeleteExternalService,
  useDeleteStaticHost,
  useServerTypeCatalog,
  useUpsertCostOverride,
} from "@/api/queries";
import { formatCost } from "@/lib/format";

// ---------------------------------------------------------------------------
// Static Hosts
// ---------------------------------------------------------------------------

export function StaticHostsTab() {
  const list = useAdminStaticHosts();
  const create = useCreateStaticHost();
  const del = useDeleteStaticHost();
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({
    hostname: "",
    project: "",
    environment: "prod",
    provider: "proxmox",
    ip: "",
    cost_monthly: "",
  });

  return (
    <section>
      <SectionHeader title="Static Hosts" onAdd={() => setShowForm(!showForm)} adding={showForm} />
      {showForm && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await create.mutateAsync({
              hostname: form.hostname,
              project: form.project,
              environment: form.environment,
              provider: form.provider,
              ip: form.ip || undefined,
              cost_monthly: form.cost_monthly ? Number(form.cost_monthly) : undefined,
            } as Partial<{ hostname: string; project: string; environment: string; provider: string; ip: string; cost_monthly: number }>);
            setForm({ hostname: "", project: "", environment: "prod", provider: "proxmox", ip: "", cost_monthly: "" });
            setShowForm(false);
          }}
          className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-2 gap-2"
        >
          <Input label="Hostname" value={form.hostname} onChange={(v) => setForm({ ...form, hostname: v })} required />
          <Input label="Project" value={form.project} onChange={(v) => setForm({ ...form, project: v })} required />
          <Input label="Environment" value={form.environment} onChange={(v) => setForm({ ...form, environment: v })} required />
          <Input label="Provider" value={form.provider} onChange={(v) => setForm({ ...form, provider: v })} required />
          <Input label="IP" value={form.ip} onChange={(v) => setForm({ ...form, ip: v })} />
          <Input label="Cost (€/mo)" value={form.cost_monthly} onChange={(v) => setForm({ ...form, cost_monthly: v })} />
          <div className="col-span-2 flex justify-end">
            <button type="submit" className="rounded bg-accent px-3 py-2 text-white text-sm font-medium">
              Save
            </button>
          </div>
        </form>
      )}
      <SimpleTable
        columns={["Hostname", "Project", "Env", "Provider", "IP", "Cost"]}
        rows={(list.data?.items ?? []).map((h) => ({
          id: h.id,
          values: [h.hostname, h.project, h.environment, h.provider, h.ip ?? "—", formatCost(h.cost_monthly)],
          onDelete: () => del.mutate(h.id),
        }))}
      />
    </section>
  );
}

// ---------------------------------------------------------------------------
// External Services
// ---------------------------------------------------------------------------

export function ExternalServicesTab() {
  const list = useAdminExternalServices();
  const create = useCreateExternalService();
  const del = useDeleteExternalService();
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({
    project: "",
    platform: "cloudflare",
    name: "",
    url: "",
    cost_monthly_eur: "",
  });

  return (
    <section>
      <SectionHeader title="External Services" onAdd={() => setShowForm(!showForm)} adding={showForm} />
      {showForm && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await create.mutateAsync({
              project: form.project,
              platform: form.platform,
              name: form.name,
              url: form.url || undefined,
              cost_monthly_eur: form.cost_monthly_eur ? Number(form.cost_monthly_eur) : undefined,
            } as Partial<{ project: string; platform: string; name: string; url: string; cost_monthly_eur: number }>);
            setForm({ project: "", platform: "cloudflare", name: "", url: "", cost_monthly_eur: "" });
            setShowForm(false);
          }}
          className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-2 gap-2"
        >
          <Input label="Project" value={form.project} onChange={(v) => setForm({ ...form, project: v })} required />
          <Input label="Platform" value={form.platform} onChange={(v) => setForm({ ...form, platform: v })} required />
          <Input label="Name" value={form.name} onChange={(v) => setForm({ ...form, name: v })} required />
          <Input label="URL" value={form.url} onChange={(v) => setForm({ ...form, url: v })} />
          <Input label="Cost (€/mo)" value={form.cost_monthly_eur} onChange={(v) => setForm({ ...form, cost_monthly_eur: v })} />
          <div className="col-span-2 flex justify-end">
            <button type="submit" className="rounded bg-accent px-3 py-2 text-white text-sm font-medium">
              Save
            </button>
          </div>
        </form>
      )}
      <SimpleTable
        columns={["Platform", "Name", "Project", "URL", "Cost"]}
        rows={(list.data?.items ?? []).map((s) => ({
          id: s.id,
          values: [s.platform, s.name, s.project, s.url ?? "—", formatCost(s.cost_monthly_eur)],
          onDelete: () => del.mutate(s.id),
        }))}
      />
    </section>
  );
}

// ---------------------------------------------------------------------------
// Server Types (read-only)
// ---------------------------------------------------------------------------

export function ServerTypesTab() {
  const list = useServerTypeCatalog();
  return (
    <section>
      <h2 className="font-semibold mb-3">Server Types</h2>
      <p className="text-muted text-sm mb-3">
        Synced from providers each scheduler cycle. Read-only.
      </p>
      <div className="rounded-lg border border-border bg-surface overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-muted bg-bg">
            <tr>
              <th className="px-3 py-2 text-left">Provider</th>
              <th className="px-3 py-2 text-left">Name</th>
              <th className="px-3 py-2 text-right">CPU</th>
              <th className="px-3 py-2 text-right">RAM (GB)</th>
              <th className="px-3 py-2 text-right">Disk (GB)</th>
              <th className="px-3 py-2 text-right">Cost</th>
            </tr>
          </thead>
          <tbody>
            {(list.data?.items ?? []).map((t) => (
              <tr key={`${t.provider}:${t.name}`} className="border-t border-border">
                <td className="px-3 py-2 text-muted">{t.provider}</td>
                <td className="px-3 py-2 font-mono">{t.name}</td>
                <td className="px-3 py-2 text-right">{t.cpu_cores}</td>
                <td className="px-3 py-2 text-right">{t.ram_gb}</td>
                <td className="px-3 py-2 text-right">{t.disk_gb ?? "—"}</td>
                <td className="px-3 py-2 text-right">{formatCost(t.cost_monthly)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Cost Overrides (keyed by hostname, not id)
// ---------------------------------------------------------------------------

export function CostOverridesTab() {
  const list = useCostOverrides();
  const upsert = useUpsertCostOverride();
  const del = useDeleteCostOverride();
  const [hostname, setHostname] = useState("");
  const [cost, setCost] = useState("");
  const [note, setNote] = useState("");

  return (
    <section>
      <h2 className="font-semibold mb-3">Cost Overrides</h2>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          await upsert.mutateAsync({
            hostname,
            cost_monthly_eur: Number(cost),
            note: note || null,
          });
          setHostname("");
          setCost("");
          setNote("");
        }}
        className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-3 gap-2"
      >
        <Input label="Hostname" value={hostname} onChange={setHostname} required />
        <Input label="Cost (€/mo)" value={cost} onChange={setCost} required />
        <Input label="Note" value={note} onChange={setNote} />
        <div className="col-span-3 flex justify-end">
          <button type="submit" className="rounded bg-accent px-3 py-2 text-white text-sm font-medium">
            Save
          </button>
        </div>
      </form>
      <div className="rounded-lg border border-border bg-surface overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-muted bg-bg">
            <tr>
              <th className="px-3 py-2 text-left">Hostname</th>
              <th className="px-3 py-2 text-right">Cost</th>
              <th className="px-3 py-2 text-left">Note</th>
              <th className="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            {(list.data?.items ?? []).map((o) => (
              <tr key={o.hostname} className="border-t border-border">
                <td className="px-3 py-2 font-mono">{o.hostname}</td>
                <td className="px-3 py-2 text-right">{formatCost(o.cost_monthly_eur)}</td>
                <td className="px-3 py-2 text-muted">{o.note ?? "—"}</td>
                <td className="px-3 py-2 text-right">
                  <button
                    onClick={() => {
                      if (confirm(`Delete override for ${o.hostname}?`)) del.mutate(o.hostname);
                    }}
                    className="text-red hover:underline text-sm"
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Shared bits
// ---------------------------------------------------------------------------

function SectionHeader({
  title,
  onAdd,
  adding,
}: {
  title: string;
  onAdd: () => void;
  adding: boolean;
}) {
  return (
    <div className="flex items-center justify-between mb-3">
      <h2 className="font-semibold">{title}</h2>
      <button
        onClick={onAdd}
        className="rounded border border-border px-2 py-1 text-sm hover:bg-surface"
      >
        {adding ? "Cancel" : "+ Add"}
      </button>
    </div>
  );
}

function Input({
  label,
  value,
  onChange,
  required,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  required?: boolean;
}) {
  return (
    <label className="block text-sm">
      <span className="text-xs uppercase text-muted">{label}</span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        required={required}
        className="mt-0.5 w-full rounded border border-border bg-bg px-3 py-2"
      />
    </label>
  );
}

function SimpleTable({
  columns,
  rows,
}: {
  columns: string[];
  rows: { id: number | string; values: (string | number)[]; onDelete?: () => void }[];
}) {
  return (
    <div className="rounded-lg border border-border bg-surface overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-muted bg-bg">
          <tr>
            {columns.map((c) => (
              <th key={c} className="px-3 py-2 text-left">
                {c}
              </th>
            ))}
            <th className="px-3 py-2"></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className="border-t border-border">
              {r.values.map((v, i) => (
                <td key={i} className="px-3 py-2">
                  {v}
                </td>
              ))}
              <td className="px-3 py-2 text-right">
                {r.onDelete && (
                  <button
                    onClick={() => {
                      if (confirm("Delete?")) r.onDelete?.();
                    }}
                    className="text-red hover:underline text-sm"
                  >
                    Delete
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
