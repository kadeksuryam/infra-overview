/** Cost override upsert form logic — extracted from Misc.tsx */
import { useState } from "react";

import {
  useCostOverrides,
  useDeleteCostOverride,
  useUpsertCostOverride,
} from "@/api/queries";

export function useCostOverrideForm() {
  const list = useCostOverrides();
  const upsert = useUpsertCostOverride();
  const del = useDeleteCostOverride();

  const [hostname, setHostname] = useState("");
  const [cost, setCost] = useState("");
  const [note, setNote] = useState("");

  function startEdit(o: { hostname: string; cost_monthly_eur: number; note: string | null }) {
    setHostname(o.hostname);
    setCost(String(o.cost_monthly_eur));
    setNote(o.note ?? "");
  }

  function reset() {
    setHostname("");
    setCost("");
    setNote("");
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await upsert.mutateAsync({
        hostname,
        cost_monthly_eur: Number(cost),
        note: note || null,
      });
      reset();
    } catch {
      // errors handled by mutation's onError / sonner
    }
  }

  return {
    list,
    del,
    hostname,
    setHostname,
    cost,
    setCost,
    note,
    setNote,
    startEdit,
    submit,
  };
}
