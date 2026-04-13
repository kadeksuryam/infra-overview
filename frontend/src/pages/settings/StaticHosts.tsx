/** Static hosts settings tab — pure view, logic in useStaticHostForm. */
import { Button } from "@/components/ui/button";
import { Input } from "@/components/Input";
import { useStaticHostForm } from "@/hooks/useStaticHostForm";
import { formatCost } from "@/lib/format";
import { SectionHeader, CustomerSelect, EditableTable } from "./shared";

export function StaticHostsTab() {
  const h = useStaticHostForm();

  return (
    <section>
      <SectionHeader title="Static Hosts" onAdd={h.toggle} adding={h.isOpen} />

      {h.isOpen && (
        <form onSubmit={h.submit} className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-2 gap-2">
          <h3 className="col-span-2 font-semibold text-sm">
            {h.isEditing ? "Edit static host" : "Add static host"}
          </h3>
          <Input label="Hostname" value={h.form.hostname} onValueChange={(v) => h.setForm({ ...h.form, hostname: v })} required />
          <CustomerSelect value={h.form.customer_slug} customers={h.customers.data?.items ?? []} onChange={(v) => h.setForm({ ...h.form, customer_slug: v })} />
          <Input label="Project" value={h.form.project} onValueChange={(v) => h.setForm({ ...h.form, project: v })} required />
          <Input label="Environment" value={h.form.environment} onValueChange={(v) => h.setForm({ ...h.form, environment: v })} required />
          <Input label="Provider" value={h.form.provider} onValueChange={(v) => h.setForm({ ...h.form, provider: v })} required />
          <Input label="IP" value={h.form.ip} onValueChange={(v) => h.setForm({ ...h.form, ip: v })} />
          <Input label="Cost (EUR/mo)" value={h.form.cost_monthly} onValueChange={(v) => h.setForm({ ...h.form, cost_monthly: v })} />
          <div className="col-span-2 flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={h.cancel}>Cancel</Button>
            <Button type="submit">{h.isEditing ? "Update" : "Save"}</Button>
          </div>
        </form>
      )}

      <EditableTable
        columns={["Hostname", "Customer", "Project", "Env", "Provider", "IP", "Cost"]}
        rows={(h.list.data?.items ?? []).map((host) => ({
          id: host.id,
          values: [
            host.hostname,
            host.customer_slug ?? "—",
            host.project,
            host.environment,
            host.provider,
            host.ip ?? "—",
            formatCost(host.cost_monthly),
          ],
          onEdit: () => h.startEdit(host),
          onDelete: () => h.del.mutate(host.id),
        }))}
      />
    </section>
  );
}
