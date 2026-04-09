import { useState } from "react";

import {
  useAdminCustomers,
  useAdminProviders,
  useCreateAdminProvider,
  useDeleteAdminProvider,
  useTestProvider,
  useTriggerSync,
  useUpdateAdminProvider,
} from "@/api/queries";
import { useToast } from "@/components/Toast";
import type { AdminProvider } from "@/types";

const PROVIDER_TYPES: { value: string; label: string; fields: string[] }[] = [
  { value: "hetzner_cloud", label: "Hetzner Cloud", fields: ["token"] },
  { value: "hetzner_robot", label: "Hetzner Robot", fields: ["username", "password"] },
  { value: "cloudflare", label: "Cloudflare", fields: ["api_token", "account_id"] },
];

function _isSecret(field: string): boolean {
  return (
    field.includes("token") || field.includes("password") || field === "api_token"
  );
}

export function ProvidersTab() {
  const list = useAdminProviders();
  const customers = useAdminCustomers();
  const create = useCreateAdminProvider();
  const update = useUpdateAdminProvider();
  const del = useDeleteAdminProvider();
  const test = useTestProvider();
  const sync = useTriggerSync();
  const toast = useToast();

  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [type, setType] = useState("hetzner_cloud");
  const [name, setName] = useState("");
  const [customerSlug, setCustomerSlug] = useState("");
  const [creds, setCreds] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const def = PROVIDER_TYPES.find((p) => p.value === type)!;
  const showForm = adding || editingId !== null;

  function startAdd() {
    setType("hetzner_cloud");
    setName("");
    setCustomerSlug("");
    setCreds({});
    setAdding(true);
    setEditingId(null);
    setError(null);
    test.reset();
  }

  function startEdit(p: AdminProvider) {
    setType(p.type);
    setName(p.name);
    setCustomerSlug(p.customer_slug ?? "");
    setCreds({}); // Empty credentials in edit mode = "leave unchanged"
    setEditingId(p.id);
    setAdding(false);
    setError(null);
    test.reset();
  }

  function cancel() {
    setAdding(false);
    setEditingId(null);
    setError(null);
    test.reset();
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const body: Record<string, unknown> = {
      type,
      name: name.trim(),
      customer_slug: customerSlug || null,
    };
    // Only send credentials if any field is filled — empty in edit mode
    // means "preserve existing encrypted blob".
    const filledCreds = Object.fromEntries(
      Object.entries(creds).filter(([, v]) => v.trim()),
    );
    if (Object.keys(filledCreds).length > 0) {
      body.credentials = filledCreds;
    }
    try {
      if (editingId !== null) {
        await update.mutateAsync({ id: editingId, body });
        toast.success(`Updated ${name}`);
      } else {
        // Create requires credentials
        body.credentials = filledCreds;
        await create.mutateAsync(body);
        toast.success(`Created ${name}`);
      }
      cancel();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Save failed";
      setError(msg);
      toast.error(msg);
    }
  }

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">Providers</h2>
        <div className="flex gap-2">
          <button
            onClick={() =>
              sync.mutate(undefined, {
                onSuccess: () => toast.success("Sync triggered"),
                onError: () => toast.error("Sync failed"),
              })
            }
            className="rounded border border-border px-2 py-1 text-sm hover:bg-surface"
          >
            Sync now
          </button>
          <button
            onClick={() => (showForm ? cancel() : startAdd())}
            className="rounded border border-border px-2 py-1 text-sm hover:bg-surface"
          >
            {showForm ? "Cancel" : "+ Add"}
          </button>
        </div>
      </div>

      {showForm && (
        <form
          onSubmit={submit}
          className="rounded-lg border border-border bg-surface p-4 mb-3 space-y-2"
        >
          <h3 className="font-semibold text-sm">
            {editingId ? "Edit provider" : "Add provider"}
          </h3>
          <select
            value={type}
            onChange={(e) => {
              setType(e.target.value);
              setCreds({});
            }}
            disabled={editingId !== null}
            className="w-full rounded border border-border bg-bg px-3 py-2 disabled:opacity-50"
          >
            {PROVIDER_TYPES.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Name"
            required
            className="w-full rounded border border-border bg-bg px-3 py-2"
          />
          <select
            value={customerSlug}
            onChange={(e) => setCustomerSlug(e.target.value)}
            className="w-full rounded border border-border bg-bg px-3 py-2"
          >
            <option value="">— No customer —</option>
            {(customers.data?.items ?? []).map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name} ({c.slug})
              </option>
            ))}
          </select>
          {def.fields.map((f) => (
            <input
              key={f}
              type={_isSecret(f) ? "password" : "text"}
              value={creds[f] ?? ""}
              onChange={(e) => setCreds({ ...creds, [f]: e.target.value })}
              placeholder={editingId && _isSecret(f) ? `${f} (unchanged)` : f}
              className="w-full rounded border border-border bg-bg px-3 py-2 font-mono"
            />
          ))}
          {error && <div className="text-red text-sm">{error}</div>}
          {test.data && (
            <div className={test.data.ok ? "text-green text-sm" : "text-red text-sm"}>
              {test.data.ok ? test.data.message : test.data.error}
            </div>
          )}
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={create.isPending || update.isPending}
              className="rounded bg-accent px-3 py-2 text-white text-sm font-medium disabled:opacity-50"
            >
              {editingId ? "Update" : "Save"}
            </button>
            <button
              type="button"
              onClick={() => test.mutate({ type, credentials: creds })}
              disabled={Object.keys(creds).length === 0}
              className="rounded border border-border px-3 py-2 text-sm disabled:opacity-50"
            >
              Test connection
            </button>
          </div>
        </form>
      )}

      <div className="rounded-lg border border-border bg-surface overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-muted bg-bg">
            <tr>
              <th className="px-3 py-2 text-left">Type</th>
              <th className="px-3 py-2 text-left">Name</th>
              <th className="px-3 py-2 text-left">Customer</th>
              <th className="px-3 py-2 text-left">Last Sync</th>
              <th className="px-3 py-2 text-right">Servers</th>
              <th className="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            {(list.data?.items ?? []).map((p) => (
              <tr key={p.id} className="border-t border-border">
                <td className="px-3 py-2">{p.type}</td>
                <td className="px-3 py-2">{p.name}</td>
                <td className="px-3 py-2 text-muted">{p.customer_slug ?? "—"}</td>
                <td className="px-3 py-2 text-muted">
                  {p.last_sync_status ?? "never"}
                  {p.last_sync_error && (
                    <span className="text-red ml-2" title={p.last_sync_error}>
                      ⚠
                    </span>
                  )}
                </td>
                <td className="px-3 py-2 text-right">{p.server_count}</td>
                <td className="px-3 py-2 text-right space-x-2">
                  <button
                    onClick={() => startEdit(p)}
                    className="text-accent hover:underline text-sm"
                  >
                    Edit
                  </button>
                  <button
                    onClick={() => {
                      if (confirm(`Delete ${p.name}?`)) {
                        del.mutate(p.id, {
                          onSuccess: () => toast.success(`Deleted ${p.name}`),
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
