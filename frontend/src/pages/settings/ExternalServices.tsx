/** External services settings tab — pure view, logic in useExternalServiceForm. */
import { Button } from "@/components/ui/button";
import { Input } from "@/components/Input";
import { useExternalServiceForm } from "@/hooks/useExternalServiceForm";
import { formatCost } from "@/lib/format";
import { SectionHeader, CustomerSelect, EditableTable } from "./shared";

export function ExternalServicesTab() {
  const s = useExternalServiceForm();

  return (
    <section>
      <SectionHeader title="External Services" onAdd={s.toggle} adding={s.isOpen} />

      {s.isOpen && (
        <form onSubmit={s.submit} className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-2 gap-2">
          <h3 className="col-span-2 font-semibold text-sm">
            {s.isEditing ? "Edit external service" : "Add external service"}
          </h3>
          <CustomerSelect value={s.form.customer_slug} customers={s.customers.data?.items ?? []} onChange={(v) => s.setForm({ ...s.form, customer_slug: v })} />
          <Input label="Project" value={s.form.project} onValueChange={(v) => s.setForm({ ...s.form, project: v })} required />
          <Input label="Platform" value={s.form.platform} onValueChange={(v) => s.setForm({ ...s.form, platform: v })} required />
          <Input label="Name" value={s.form.name} onValueChange={(v) => s.setForm({ ...s.form, name: v })} required />
          <Input label="Description" value={s.form.description} onValueChange={(v) => s.setForm({ ...s.form, description: v })} />
          <Input label="URL" value={s.form.url} onValueChange={(v) => s.setForm({ ...s.form, url: v })} />
          <Input label="Cost (EUR/mo)" value={s.form.cost_monthly_eur} onValueChange={(v) => s.setForm({ ...s.form, cost_monthly_eur: v })} />
          <div className="col-span-2 flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={s.cancel}>Cancel</Button>
            <Button type="submit">{s.isEditing ? "Update" : "Save"}</Button>
          </div>
        </form>
      )}

      <EditableTable
        columns={["Platform", "Name", "Customer", "Project", "URL", "Cost"]}
        rows={(s.list.data?.items ?? []).map((svc) => ({
          id: svc.id,
          values: [
            svc.platform,
            svc.name,
            svc.customer_slug ?? "—",
            svc.project,
            svc.url ?? "—",
            formatCost(svc.cost_monthly_eur),
          ],
          onEdit: () => s.startEdit(svc),
          onDelete: () => s.del.mutate(svc.id),
        }))}
      />
    </section>
  );
}
