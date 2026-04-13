/** Customers settings tab — pure view, logic in useCustomerForm. */
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/Input";
import { useCustomerForm } from "@/hooks/useCustomerForm";

export function CustomersTab() {
  const c = useCustomerForm();

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">Customers</h2>
        <Button variant="outline" onClick={c.toggle}>
          {c.isOpen ? "Cancel" : "+ Add"}
        </Button>
      </div>

      {c.isOpen && (
        <form onSubmit={c.submit} className="rounded border border-border bg-surface p-4 mb-3 space-y-4">
          <h3 className="font-semibold text-ui">{c.isEditing ? "Edit customer" : "Add customer"}</h3>

          <div className="grid grid-cols-2 gap-2">
            <Input label="Name" value={c.form.name} onValueChange={c.setName} required />
            <Input label="Slug" value={c.form.slug} onValueChange={c.setSlug} required mono />
          </div>

          <details open={!!c.form.prometheus_url}>
            <summary className="cursor-pointer text-ui font-semibold">Prometheus</summary>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <Input label="URL" value={c.form.prometheus_url} onValueChange={(v) => c.setForm({ ...c.form, prometheus_url: v })} />
              <Input label="Bearer token" value={c.form.prometheus_token} type="password" placeholder={c.isEditing ? "(unchanged)" : ""} onValueChange={(v) => c.setForm({ ...c.form, prometheus_token: v })} />
            </div>
          </details>

          <details open={!!c.form.grafana_url}>
            <summary className="cursor-pointer text-ui font-semibold">Grafana</summary>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <Input label="URL" value={c.form.grafana_url} onValueChange={(v) => c.setForm({ ...c.form, grafana_url: v })} />
              <Input label="Dashboard UID" value={c.form.grafana_dashboard_uid} onValueChange={(v) => c.setForm({ ...c.form, grafana_dashboard_uid: v })} />
            </div>
          </details>

          <details open={!!c.form.uptime_kuma_url}>
            <summary className="cursor-pointer text-ui font-semibold">Uptime Kuma</summary>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <Input label="URL" value={c.form.uptime_kuma_url} onValueChange={(v) => c.setForm({ ...c.form, uptime_kuma_url: v })} />
              <Input label="API key" value={c.form.uptime_kuma_api_key} type="password" placeholder={c.isEditing ? "(unchanged)" : ""} onValueChange={(v) => c.setForm({ ...c.form, uptime_kuma_api_key: v })} />
            </div>
          </details>

          <details open={c.form.healthcheck_endpoints.length > 0}>
            <summary className="cursor-pointer text-ui font-semibold">
              Probe targets ({c.form.healthcheck_endpoints.length})
            </summary>
            <div className="space-y-2 mt-2">
              {c.form.healthcheck_endpoints.map((ep, idx) => (
                <div key={idx} className="grid grid-cols-12 gap-2 items-end p-2 rounded border border-border bg-bg">
                  <div className="col-span-5">
                    <Input label="Target" value={ep.target} mono onValueChange={(v) => c.updateEndpoint(idx, { target: v })} placeholder="https://app/health or 10.0.0.1:5432" />
                  </div>
                  <div className="col-span-2">
                    <Select label="Module" value={ep.module} onChange={(e) => c.updateEndpoint(idx, { module: e.target.value as "http_2xx" | "tcp_connect" | "icmp" })}>
                      <option value="http_2xx">http_2xx</option>
                      <option value="tcp_connect">tcp_connect</option>
                      <option value="icmp">icmp</option>
                    </Select>
                  </div>
                  <div className="col-span-2">
                    <Input label="Project" value={ep.project ?? ""} onValueChange={(v) => c.updateEndpoint(idx, { project: v })} />
                  </div>
                  <div className="col-span-2">
                    <Input label="Env" value={ep.env ?? ""} onValueChange={(v) => c.updateEndpoint(idx, { env: v })} />
                  </div>
                  <button type="button" onClick={() => c.removeEndpoint(idx)} className="text-red text-lg leading-none px-2 hover:bg-red/10 rounded" aria-label="Remove">×</button>
                </div>
              ))}
              <button type="button" onClick={c.addEndpoint} className="text-ui text-accent hover:underline">+ Add probe target</button>
            </div>
          </details>

          <details>
            <summary className="cursor-pointer text-ui font-semibold">Healthcheck timeout</summary>
            <Input label="Seconds" value={String(c.form.healthcheck_timeout)} type="number" onValueChange={(v) => c.setForm({ ...c.form, healthcheck_timeout: Number(v) || 5 })} />
          </details>

          {c.error && <div className="text-red text-ui">{c.error}</div>}

          <div className="flex gap-2 pt-2">
            <Button type="submit">{c.isEditing ? "Update" : "Save"}</Button>
            <Button type="button" variant="outline" onClick={c.cancel}>Cancel</Button>
          </div>
        </form>
      )}

      <div className="rounded border border-border bg-surface overflow-x-auto">
        <table className="w-full text-ui">
          <thead className="text-muted bg-bg">
            <tr>
              <th className="px-3 py-2 text-left">Name</th>
              <th className="px-3 py-2 text-left">Slug</th>
              <th className="px-3 py-2 text-left">Prometheus</th>
              <th className="px-3 py-2 text-left">Grafana</th>
              <th className="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            {(c.list.data?.items ?? []).map((cust) => (
              <tr key={cust.id} className="border-t border-border">
                <td className="px-3 py-2">{cust.name}</td>
                <td className="px-3 py-2 font-mono text-muted">{cust.slug}</td>
                <td className="px-3 py-2 text-muted truncate max-w-xs">{cust.prometheus_url ?? "—"}</td>
                <td className="px-3 py-2 text-muted truncate max-w-xs">{cust.grafana_url ?? "—"}</td>
                <td className="px-3 py-2 text-right space-x-2">
                  <Button variant="ghost" size="sm" onClick={() => c.startEdit(cust)}>Edit</Button>
                  <Button variant="ghost" size="sm" className="text-red" onClick={() => { if (confirm(`Delete ${cust.name}?`)) c.del.mutate(cust.id); }}>Delete</Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
