/** Cost overrides settings tab — pure view, logic in useCostOverrideForm. */
import { Button } from "@/components/ui/button";
import { Input } from "@/components/Input";
import { useCostOverrideForm } from "@/hooks/useCostOverrideForm";
import { formatCost } from "@/lib/format";

export function CostOverridesTab() {
  const c = useCostOverrideForm();

  return (
    <section>
      <h2 className="font-semibold mb-3">Cost Overrides</h2>

      <form onSubmit={c.submit} className="rounded-lg border border-border bg-surface p-4 mb-3 grid grid-cols-3 gap-2">
        <Input label="Hostname" value={c.hostname} onValueChange={c.setHostname} required />
        <Input label="Cost (EUR/mo)" value={c.cost} onValueChange={c.setCost} required />
        <Input label="Note" value={c.note} onValueChange={c.setNote} />
        <div className="col-span-3 flex justify-end">
          <Button type="submit">Save / upsert</Button>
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
            {(c.list.data?.items ?? []).map((o) => (
              <tr key={o.hostname} className="border-t border-border">
                <td className="px-3 py-2 font-mono">{o.hostname}</td>
                <td className="px-3 py-2 text-right">{formatCost(o.cost_monthly_eur)}</td>
                <td className="px-3 py-2 text-muted">{o.note ?? "—"}</td>
                <td className="px-3 py-2 text-right space-x-2">
                  <Button variant="ghost" size="sm" onClick={() => c.startEdit(o)}>Edit</Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="text-red"
                    onClick={() => {
                      if (confirm(`Delete override for ${o.hostname}?`)) c.del.mutate(o.hostname);
                    }}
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
