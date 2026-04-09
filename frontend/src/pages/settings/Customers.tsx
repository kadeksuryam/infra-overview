import { useState } from "react";

import {
  useAdminCustomers,
  useCreateAdminCustomer,
  useDeleteAdminCustomer,
} from "@/api/queries";

export function CustomersTab() {
  const list = useAdminCustomers();
  const create = useCreateAdminCustomer();
  const del = useDeleteAdminCustomer();
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [error, setError] = useState<string | null>(null);

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">Customers</h2>
        <button
          onClick={() => setShowForm(!showForm)}
          className="rounded border border-border px-2 py-1 text-sm hover:bg-surface"
        >
          {showForm ? "Cancel" : "+ Add"}
        </button>
      </div>

      {showForm && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              await create.mutateAsync({ name, slug });
              setName("");
              setSlug("");
              setShowForm(false);
            } catch (err: unknown) {
              setError(err instanceof Error ? err.message : "Failed");
            }
          }}
          className="rounded-lg border border-border bg-surface p-4 mb-3 space-y-2"
        >
          <input
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (!slug) {
                setSlug(
                  e.target.value
                    .toLowerCase()
                    .replace(/[^a-z0-9-]+/g, "-")
                    .replace(/^-|-$/g, ""),
                );
              }
            }}
            placeholder="Name"
            required
            className="w-full rounded border border-border bg-bg px-3 py-2"
          />
          <input
            value={slug}
            onChange={(e) => setSlug(e.target.value)}
            placeholder="slug"
            required
            className="w-full rounded border border-border bg-bg px-3 py-2 font-mono"
          />
          {error && <div className="text-red text-sm">{error}</div>}
          <button
            type="submit"
            className="rounded bg-accent px-3 py-2 text-white text-sm font-medium"
          >
            Save
          </button>
        </form>
      )}

      <div className="rounded-lg border border-border bg-surface overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-muted bg-bg">
            <tr>
              <th className="px-3 py-2 text-left">Name</th>
              <th className="px-3 py-2 text-left">Slug</th>
              <th className="px-3 py-2 text-left">Prometheus</th>
              <th className="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            {(list.data?.items ?? []).map((c) => (
              <tr key={c.id} className="border-t border-border">
                <td className="px-3 py-2">{c.name}</td>
                <td className="px-3 py-2 font-mono text-muted">{c.slug}</td>
                <td className="px-3 py-2 text-muted truncate max-w-xs">
                  {c.prometheus_url ?? "—"}
                </td>
                <td className="px-3 py-2 text-right">
                  <button
                    onClick={() => {
                      if (confirm(`Delete ${c.name}?`)) del.mutate(c.id);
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
