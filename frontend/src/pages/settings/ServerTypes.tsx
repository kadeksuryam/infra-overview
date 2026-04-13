/** Server types settings tab — read-only, data synced from providers. */
import { useServerTypeCatalog } from "@/api/queries";
import { formatCost } from "@/lib/format";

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
