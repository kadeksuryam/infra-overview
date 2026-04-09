/**
 * StaticHosts, ExternalServices, ServerTypes (read-only), CostOverrides.
 * Each tab supports add + edit + delete (cost overrides via upsert).
 */
import { useState } from "react";

import {
  useAdminCustomers,
  useAdminExternalServices,
  useAdminStaticHosts,
  useCostOverrides,
  useCreateExternalService,
  useCreateStaticHost,
  useDeleteCostOverride,
  useDeleteExternalService,
  useDeleteStaticHost,
  useServerTypeCatalog,
  useUpdateExternalService,
  useUpdateStaticHost,
  useUpsertCostOverride,
} from "@/api/queries";
import { useToast } from "@/components/Toast";
import { formatCost } from "@/lib/format";
import type { AdminExternalService, AdminStaticHost } from "@/types";

// ---------------------------------------------------------------------------
// Static Hosts
// ---------------------------------------------------------------------------

interface StaticHostForm {
  hostname: string;
  customer_slug: string;
  project: string;
  environment: string;
  provider: string;
  ip: string;
  cost_monthly: string;
}

const _emptyStaticHost: StaticHostForm = {
  hostname: "",
  customer_slug: "",
  project: "",
  environment: "prod",
  provider: "proxmox",
  ip: "",
  cost_monthly: "",
};

export function StaticHostsTab() {
  const list = useAdminStaticHosts();
  const customers = useAdminCustomers();
  const create = useCreateStaticHost();
  const update = useUpdateStaticHost();
  const del = useDeleteStaticHost();
  const toast = useToast();

  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<StaticHostForm>(_emptyStaticHost);
  const showForm = adding || editingId !== null;

  function startAdd() {
    setForm(_emptyStaticHost);
    setAdding(true);
    setEditingId(null);
  }

  function startEdit(h: AdminStaticHost) {
    setForm({
      hostname: h.hostname,
      customer_slug: h.customer_slug ?? "",
      project: h.project,
      environment: h.environment,
      provider: h.provider,
      ip: h.ip ?? "",
      cost_monthly:
        h.cost_monthly !== null && h.cost_monthly !== undefined
          ? String(h.cost_monthly)
          : "",
    });
    setEditingId(h.id);
    setAdding(false);
  }

  function cancel() {
    setAdding(false);
    setEditingId(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const body: Partial<AdminStaticHost> = {
      hostname: form.hostname,
      customer_slug: form.customer_slug || null,
      project: form.project,
      environment: form.environment,
      provider: form.provider,
      ip: form.ip || null,
      cost_monthly: form.cost_monthly ? Number(form.cost_monthly) : null,
    };
    try {
      if (editingId !== null) {
        await update.mutateAsync({ id: editingId, body });
        toast.success(`Updated ${form.hostname}`);
      } else {
        await create.mutateAsync(body);
        toast.success(`Created ${form.hostname}`);
      }
      cancel();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Save failed");
    }
  }

  return (
    <section>
      <SectionHeader
        title="Static Hosts"
        onAdd={() => (showForm ? cancel() : startAdd())}
        adding={showForm}
      />
      {showForm && (
        <form
          onSubmit={submit}
          className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-2 gap-2"
        >
          <h3 className="col-span-2 font-semibold text-sm">
            {editingId ? "Edit static host" : "Add static host"}
          </h3>
          <Input
            label="Hostname"
            value={form.hostname}
            onChange={(v) => setForm({ ...form, hostname: v })}
            required
          />
          <CustomerSelect
            value={form.customer_slug}
            customers={customers.data?.items ?? []}
            onChange={(v) => setForm({ ...form, customer_slug: v })}
          />
          <Input
            label="Project"
            value={form.project}
            onChange={(v) => setForm({ ...form, project: v })}
            required
          />
          <Input
            label="Environment"
            value={form.environment}
            onChange={(v) => setForm({ ...form, environment: v })}
            required
          />
          <Input
            label="Provider"
            value={form.provider}
            onChange={(v) => setForm({ ...form, provider: v })}
            required
          />
          <Input
            label="IP"
            value={form.ip}
            onChange={(v) => setForm({ ...form, ip: v })}
          />
          <Input
            label="Cost (€/mo)"
            value={form.cost_monthly}
            onChange={(v) => setForm({ ...form, cost_monthly: v })}
          />
          <div className="col-span-2 flex justify-end gap-2">
            <button
              type="button"
              onClick={cancel}
              className="rounded border border-border px-3 py-2 text-sm"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded bg-accent px-3 py-2 text-white text-sm font-medium"
            >
              {editingId ? "Update" : "Save"}
            </button>
          </div>
        </form>
      )}
      <EditableTable
        columns={["Hostname", "Customer", "Project", "Env", "Provider", "IP", "Cost"]}
        rows={(list.data?.items ?? []).map((h) => ({
          id: h.id,
          values: [
            h.hostname,
            h.customer_slug ?? "—",
            h.project,
            h.environment,
            h.provider,
            h.ip ?? "—",
            formatCost(h.cost_monthly),
          ],
          onEdit: () => startEdit(h),
          onDelete: () =>
            del.mutate(h.id, {
              onSuccess: () => toast.success(`Deleted ${h.hostname}`),
              onError: () => toast.error("Delete failed"),
            }),
        }))}
      />
    </section>
  );
}

// ---------------------------------------------------------------------------
// External Services
// ---------------------------------------------------------------------------

interface ExternalServiceForm {
  customer_slug: string;
  project: string;
  platform: string;
  name: string;
  description: string;
  url: string;
  cost_monthly_eur: string;
}

const _emptyExternalService: ExternalServiceForm = {
  customer_slug: "",
  project: "",
  platform: "cloudflare",
  name: "",
  description: "",
  url: "",
  cost_monthly_eur: "",
};

export function ExternalServicesTab() {
  const list = useAdminExternalServices();
  const customers = useAdminCustomers();
  const create = useCreateExternalService();
  const update = useUpdateExternalService();
  const del = useDeleteExternalService();
  const toast = useToast();

  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<ExternalServiceForm>(_emptyExternalService);
  const showForm = adding || editingId !== null;

  function startAdd() {
    setForm(_emptyExternalService);
    setAdding(true);
    setEditingId(null);
  }

  function startEdit(s: AdminExternalService) {
    setForm({
      customer_slug: s.customer_slug ?? "",
      project: s.project,
      platform: s.platform,
      name: s.name,
      description: s.description ?? "",
      url: s.url ?? "",
      cost_monthly_eur:
        s.cost_monthly_eur !== null && s.cost_monthly_eur !== undefined
          ? String(s.cost_monthly_eur)
          : "",
    });
    setEditingId(s.id);
    setAdding(false);
  }

  function cancel() {
    setAdding(false);
    setEditingId(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const body: Partial<AdminExternalService> = {
      customer_slug: form.customer_slug || null,
      project: form.project,
      platform: form.platform,
      name: form.name,
      description: form.description || null,
      url: form.url || null,
      cost_monthly_eur: form.cost_monthly_eur
        ? Number(form.cost_monthly_eur)
        : null,
    };
    try {
      if (editingId !== null) {
        await update.mutateAsync({ id: editingId, body });
        toast.success(`Updated ${form.name}`);
      } else {
        await create.mutateAsync(body);
        toast.success(`Created ${form.name}`);
      }
      cancel();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Save failed");
    }
  }

  return (
    <section>
      <SectionHeader
        title="External Services"
        onAdd={() => (showForm ? cancel() : startAdd())}
        adding={showForm}
      />
      {showForm && (
        <form
          onSubmit={submit}
          className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-2 gap-2"
        >
          <h3 className="col-span-2 font-semibold text-sm">
            {editingId ? "Edit external service" : "Add external service"}
          </h3>
          <CustomerSelect
            value={form.customer_slug}
            customers={customers.data?.items ?? []}
            onChange={(v) => setForm({ ...form, customer_slug: v })}
          />
          <Input
            label="Project"
            value={form.project}
            onChange={(v) => setForm({ ...form, project: v })}
            required
          />
          <Input
            label="Platform"
            value={form.platform}
            onChange={(v) => setForm({ ...form, platform: v })}
            required
          />
          <Input
            label="Name"
            value={form.name}
            onChange={(v) => setForm({ ...form, name: v })}
            required
          />
          <Input
            label="Description"
            value={form.description}
            onChange={(v) => setForm({ ...form, description: v })}
          />
          <Input
            label="URL"
            value={form.url}
            onChange={(v) => setForm({ ...form, url: v })}
          />
          <Input
            label="Cost (€/mo)"
            value={form.cost_monthly_eur}
            onChange={(v) => setForm({ ...form, cost_monthly_eur: v })}
          />
          <div className="col-span-2 flex justify-end gap-2">
            <button
              type="button"
              onClick={cancel}
              className="rounded border border-border px-3 py-2 text-sm"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded bg-accent px-3 py-2 text-white text-sm font-medium"
            >
              {editingId ? "Update" : "Save"}
            </button>
          </div>
        </form>
      )}
      <EditableTable
        columns={["Platform", "Name", "Customer", "Project", "URL", "Cost"]}
        rows={(list.data?.items ?? []).map((s) => ({
          id: s.id,
          values: [
            s.platform,
            s.name,
            s.customer_slug ?? "—",
            s.project,
            s.url ?? "—",
            formatCost(s.cost_monthly_eur),
          ],
          onEdit: () => startEdit(s),
          onDelete: () =>
            del.mutate(s.id, {
              onSuccess: () => toast.success(`Deleted ${s.name}`),
              onError: () => toast.error("Delete failed"),
            }),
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
  const toast = useToast();
  const [hostname, setHostname] = useState("");
  const [cost, setCost] = useState("");
  const [note, setNote] = useState("");

  function startEdit(o: { hostname: string; cost_monthly_eur: number; note: string | null }) {
    setHostname(o.hostname);
    setCost(String(o.cost_monthly_eur));
    setNote(o.note ?? "");
  }

  return (
    <section>
      <h2 className="font-semibold mb-3">Cost Overrides</h2>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await upsert.mutateAsync({
              hostname,
              cost_monthly_eur: Number(cost),
              note: note || null,
            });
            toast.success(`Saved ${hostname}`);
            setHostname("");
            setCost("");
            setNote("");
          } catch (err: unknown) {
            toast.error(err instanceof Error ? err.message : "Save failed");
          }
        }}
        className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-3 gap-2"
      >
        <Input label="Hostname" value={hostname} onChange={setHostname} required />
        <Input label="Cost (€/mo)" value={cost} onChange={setCost} required />
        <Input label="Note" value={note} onChange={setNote} />
        <div className="col-span-3 flex justify-end">
          <button
            type="submit"
            className="rounded bg-accent px-3 py-2 text-white text-sm font-medium"
          >
            Save / upsert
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
                <td className="px-3 py-2 text-right space-x-2">
                  <button
                    onClick={() => startEdit(o)}
                    className="text-accent hover:underline text-sm"
                  >
                    Edit
                  </button>
                  <button
                    onClick={() => {
                      if (confirm(`Delete override for ${o.hostname}?`)) {
                        del.mutate(o.hostname, {
                          onSuccess: () => toast.success("Deleted"),
                          onError: () => toast.error("Delete failed"),
                        });
                      }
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

function CustomerSelect({
  value,
  customers,
  onChange,
}: {
  value: string;
  customers: { slug: string; name: string }[];
  onChange: (v: string) => void;
}) {
  return (
    <label className="block text-sm">
      <span className="text-xs uppercase text-muted">Customer</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="mt-0.5 w-full rounded border border-border bg-bg px-3 py-2"
      >
        <option value="">— No customer —</option>
        {customers.map((c) => (
          <option key={c.slug} value={c.slug}>
            {c.name} ({c.slug})
          </option>
        ))}
      </select>
    </label>
  );
}

function EditableTable({
  columns,
  rows,
}: {
  columns: string[];
  rows: {
    id: number | string;
    values: (string | number)[];
    onEdit?: () => void;
    onDelete?: () => void;
  }[];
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
              <td className="px-3 py-2 text-right space-x-2">
                {r.onEdit && (
                  <button
                    onClick={r.onEdit}
                    className="text-accent hover:underline text-sm"
                  >
                    Edit
                  </button>
                )}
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
