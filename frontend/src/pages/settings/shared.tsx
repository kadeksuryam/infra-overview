/** Shared components for settings tabs. */
import { Button } from "@/components/ui/button";
import { Select } from "@/components/Input";

export function SectionHeader({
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
      <Button variant="outline" onClick={onAdd}>
        {adding ? "Cancel" : "+ Add"}
      </Button>
    </div>
  );
}

export function CustomerSelect({
  value,
  customers,
  onChange,
}: {
  value: string;
  customers: { slug: string; name: string }[];
  onChange: (v: string) => void;
}) {
  return (
    <Select label="Customer" value={value} onValueChange={onChange}>
      <option value="">— No customer —</option>
      {customers.map((c) => (
        <option key={c.slug} value={c.slug}>
          {c.name} ({c.slug})
        </option>
      ))}
    </Select>
  );
}

export function EditableTable({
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
                  <Button
                    onClick={r.onEdit}
                    variant="ghost"
                    size="sm"
                  >
                    Edit
                  </Button>
                )}
                {r.onDelete && (
                  <Button
                    onClick={() => {
                      if (confirm("Delete?")) r.onDelete?.();
                    }}
                    variant="ghost"
                    size="sm"
                    className="text-red"
                  >
                    Delete
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
