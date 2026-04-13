/** General settings tab — optimization thresholds configuration. */
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/Input";
import { useAppSettings, useSaveAppSettings } from "@/api/queries";

interface ThresholdField {
  key: string;
  label: string;
  description: string;
  suffix: string;
}

const FIELDS: ThresholdField[] = [
  {
    key: "opt_cpu_under",
    label: "CPU underutilized",
    description: "Suggest downgrade when 7d avg CPU is below this",
    suffix: "%",
  },
  {
    key: "opt_ram_under",
    label: "RAM underutilized",
    description: "Suggest downgrade when 7d avg RAM is below this",
    suffix: "%",
  },
  {
    key: "opt_cpu_over",
    label: "CPU overutilized",
    description: "Suggest upgrade when 7d avg CPU is above this",
    suffix: "%",
  },
  {
    key: "opt_ram_over",
    label: "RAM overutilized",
    description: "Suggest upgrade when 7d avg RAM is above this",
    suffix: "%",
  },
  {
    key: "opt_headroom",
    label: "Headroom multiplier",
    description: "Safety margin when suggesting smaller types (e.g. 1.5 = 50% headroom)",
    suffix: "x",
  },
  {
    key: "opt_disk_waste_threshold",
    label: "Disk waste threshold",
    description: "Flag disk when usage is below this percentage",
    suffix: "%",
  },
  {
    key: "opt_disk_waste_min_gb",
    label: "Disk waste min size",
    description: "Only flag disks larger than this",
    suffix: "GB",
  },
];

export function GeneralTab() {
  const settings = useAppSettings();
  const save = useSaveAppSettings();
  const [form, setForm] = useState<Record<string, string>>({});
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (settings.data) {
      setForm(settings.data);
      setDirty(false);
    }
  }, [settings.data]);

  function handleChange(key: string, value: string) {
    setForm((prev) => ({ ...prev, [key]: value }));
    setDirty(true);
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    save.mutate(form, { onSuccess: () => setDirty(false) });
  }

  if (settings.isLoading) {
    return <div className="text-muted text-sm">Loading settings...</div>;
  }

  return (
    <section>
      <h2 className="font-semibold mb-1">Optimization thresholds</h2>
      <p className="text-muted text-sm mb-4">
        These thresholds control when the optimizer suggests downgrades, upgrades,
        or disk resizes. Changes take effect on the next scheduler cycle.
      </p>

      <form onSubmit={handleSubmit} className="space-y-4 max-w-lg">
        {FIELDS.map((f) => (
          <div key={f.key}>
            <div className="flex items-baseline gap-2">
              <div className="w-48 shrink-0">
                <Input
                  label={f.label}
                  value={form[f.key] ?? ""}
                  onValueChange={(v) => handleChange(f.key, v)}
                  type="number"
                  required
                />
              </div>
              <span className="text-muted text-sm">{f.suffix}</span>
            </div>
            <p className="text-muted text-xs mt-0.5">{f.description}</p>
          </div>
        ))}

        <div className="flex gap-2 pt-2">
          <Button type="submit" disabled={!dirty || save.isPending}>
            {save.isPending ? "Saving..." : "Save"}
          </Button>
          {dirty && (
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                if (settings.data) setForm(settings.data);
                setDirty(false);
              }}
            >
              Reset
            </Button>
          )}
        </div>
      </form>
    </section>
  );
}
