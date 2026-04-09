import { useState } from "react";

import {
  useAdminProviders,
  useCreateAdminProvider,
  useDeleteAdminProvider,
  useTestProvider,
  useTriggerSync,
} from "@/api/queries";

const PROVIDER_TYPES: { value: string; label: string; fields: string[] }[] = [
  { value: "hetzner_cloud", label: "Hetzner Cloud", fields: ["token"] },
  { value: "hetzner_robot", label: "Hetzner Robot", fields: ["username", "password"] },
  { value: "cloudflare", label: "Cloudflare", fields: ["api_token", "account_id"] },
];

export function ProvidersTab() {
  const list = useAdminProviders();
  const create = useCreateAdminProvider();
  const del = useDeleteAdminProvider();
  const test = useTestProvider();
  const sync = useTriggerSync();

  const [showForm, setShowForm] = useState(false);
  const [type, setType] = useState("hetzner_cloud");
  const [name, setName] = useState("");
  const [creds, setCreds] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const def = PROVIDER_TYPES.find((p) => p.value === type)!;

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">Providers</h2>
        <div className="flex gap-2">
          <button
            onClick={() => sync.mutate()}
            className="rounded border border-border px-2 py-1 text-sm hover:bg-surface"
          >
            Sync now
          </button>
          <button
            onClick={() => setShowForm(!showForm)}
            className="rounded border border-border px-2 py-1 text-sm hover:bg-surface"
          >
            {showForm ? "Cancel" : "+ Add"}
          </button>
        </div>
      </div>

      {showForm && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              await create.mutateAsync({ type, name, credentials: creds });
              setName("");
              setCreds({});
              setShowForm(false);
            } catch (err: unknown) {
              setError(err instanceof Error ? err.message : "Failed");
            }
          }}
          className="rounded-lg border border-border bg-surface p-4 mb-3 space-y-2"
        >
          <select
            value={type}
            onChange={(e) => {
              setType(e.target.value);
              setCreds({});
            }}
            className="w-full rounded border border-border bg-bg px-3 py-2"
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
          {def.fields.map((f) => (
            <input
              key={f}
              type={f.includes("token") || f.includes("password") || f === "api_token" ? "password" : "text"}
              value={creds[f] ?? ""}
              onChange={(e) => setCreds({ ...creds, [f]: e.target.value })}
              placeholder={f}
              className="w-full rounded border border-border bg-bg px-3 py-2 font-mono"
            />
          ))}
          {error && <div className="text-red text-sm">{error}</div>}
          {test.data && (
            <div
              className={
                test.data.ok
                  ? "text-green text-sm"
                  : "text-red text-sm"
              }
            >
              {test.data.ok ? test.data.message : test.data.error}
            </div>
          )}
          <div className="flex gap-2">
            <button
              type="submit"
              className="rounded bg-accent px-3 py-2 text-white text-sm font-medium"
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => test.mutate({ type, credentials: creds })}
              className="rounded border border-border px-3 py-2 text-sm"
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
                <td className="px-3 py-2 text-right">
                  <button
                    onClick={() => {
                      if (confirm(`Delete ${p.name}?`)) del.mutate(p.id);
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
