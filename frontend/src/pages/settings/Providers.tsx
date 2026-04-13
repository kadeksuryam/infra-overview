/** Providers settings tab — pure view, logic in useProviderForm. */
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/Input";
import { useProviderForm } from "@/hooks/useProviderForm";

const PROVIDER_TYPES: { value: string; label: string; fields: string[] }[] = [
  { value: "hetzner_cloud", label: "Hetzner Cloud", fields: ["token"] },
  { value: "hetzner_robot", label: "Hetzner Robot", fields: ["username", "password"] },
  { value: "cloudflare", label: "Cloudflare", fields: ["api_token", "account_id"] },
];

function isSecret(field: string): boolean {
  return field.includes("token") || field.includes("password") || field === "api_token";
}

export function ProvidersTab() {
  const p = useProviderForm();
  const def = PROVIDER_TYPES.find((t) => t.value === p.form.type)!;

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">Providers</h2>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => p.sync.mutate()}>Sync now</Button>
          <Button variant="outline" onClick={p.toggle}>{p.isOpen ? "Cancel" : "+ Add"}</Button>
        </div>
      </div>

      {p.isOpen && (
        <form onSubmit={p.submit} className="rounded border border-border bg-surface p-4 mb-3 space-y-2">
          <h3 className="font-semibold text-ui">{p.isEditing ? "Edit provider" : "Add provider"}</h3>
          <Select
            label="Type"
            value={p.form.type}
            onChange={(e) => p.setForm({ ...p.form, type: e.target.value, creds: {} })}
            disabled={p.isEditing}
          >
            {PROVIDER_TYPES.map((t) => (
              <option key={t.value} value={t.value}>{t.label}</option>
            ))}
          </Select>
          <Input label="Name" value={p.form.name} onValueChange={(v) => p.setForm({ ...p.form, name: v })} required />
          <Select label="Customer" value={p.form.customerSlug} onValueChange={(v) => p.setForm({ ...p.form, customerSlug: v })}>
            <option value="">— No customer —</option>
            {(p.customers.data?.items ?? []).map((c) => (
              <option key={c.slug} value={c.slug}>{c.name} ({c.slug})</option>
            ))}
          </Select>
          {def.fields.map((f) => (
            <Input
              key={f}
              label={f}
              type={isSecret(f) ? "password" : "text"}
              value={p.form.creds[f] ?? ""}
              onValueChange={(v) => p.setForm({ ...p.form, creds: { ...p.form.creds, [f]: v } })}
              placeholder={p.isEditing && isSecret(f) ? "(unchanged)" : undefined}
              mono
            />
          ))}
          {p.error && <div className="text-red text-ui">{p.error}</div>}
          {p.test.data && (
            <div className={p.test.data.ok ? "text-green text-ui" : "text-red text-ui"}>
              {p.test.data.ok ? p.test.data.message : p.test.data.error}
            </div>
          )}
          <div className="flex gap-2">
            <Button type="submit">{p.isEditing ? "Update" : "Save"}</Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => p.test.mutate({ type: p.form.type, credentials: p.form.creds })}
              disabled={Object.keys(p.form.creds).length === 0}
            >
              Test connection
            </Button>
          </div>
        </form>
      )}

      <div className="rounded border border-border bg-surface overflow-x-auto">
        <table className="w-full text-ui">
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
            {(p.list.data?.items ?? []).map((prov) => (
              <tr key={prov.id} className="border-t border-border">
                <td className="px-3 py-2">{prov.type}</td>
                <td className="px-3 py-2">{prov.name}</td>
                <td className="px-3 py-2 text-muted">{prov.customer_slug ?? "—"}</td>
                <td className="px-3 py-2 text-muted">
                  {prov.last_sync_status ?? "never"}
                  {prov.last_sync_error && <span className="text-red ml-2" title={prov.last_sync_error}>⚠</span>}
                </td>
                <td className="px-3 py-2 text-right">{prov.server_count}</td>
                <td className="px-3 py-2 text-right space-x-2">
                  <Button variant="ghost" size="sm" onClick={() => p.startEdit(prov)}>Edit</Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="text-red"
                    onClick={() => { if (confirm(`Delete ${prov.name}?`)) p.del.mutate(prov.id); }}
                  >
                    Delete
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
