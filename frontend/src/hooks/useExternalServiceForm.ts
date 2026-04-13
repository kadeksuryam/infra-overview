/** External service add/edit form logic — extracted from Misc.tsx */
import { useState } from "react";

import {
  useAdminCustomers,
  useAdminExternalServices,
  useCreateExternalService,
  useDeleteExternalService,
  useUpdateExternalService,
} from "@/api/queries";
import type { AdminExternalService } from "@/types";

export interface ExternalServiceFormValues {
  customer_slug: string;
  project: string;
  platform: string;
  name: string;
  description: string;
  url: string;
  cost_monthly_eur: string;
}

const EMPTY: ExternalServiceFormValues = {
  customer_slug: "",
  project: "",
  platform: "cloudflare",
  name: "",
  description: "",
  url: "",
  cost_monthly_eur: "",
};

export function useExternalServiceForm() {
  const list = useAdminExternalServices();
  const customers = useAdminCustomers();
  const create = useCreateExternalService();
  const update = useUpdateExternalService();
  const del = useDeleteExternalService();

  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<ExternalServiceFormValues>(EMPTY);

  const isOpen = adding || editingId !== null;
  const isEditing = editingId !== null;

  function startAdd() {
    setForm(EMPTY);
    setAdding(true);
    setEditingId(null);
  }

  function startEdit(s: AdminExternalService) {
    setForm({
      customer_slug: s.customer_slug ?? "",
      project: s.project,
      platform: s.platform,
      name: s.name,
      description: s.description ?? "",
      url: s.url ?? "",
      cost_monthly_eur:
        s.cost_monthly_eur !== null && s.cost_monthly_eur !== undefined
          ? String(s.cost_monthly_eur)
          : "",
    });
    setEditingId(s.id);
    setAdding(false);
  }

  function cancel() {
    setAdding(false);
    setEditingId(null);
  }

  function toggle() {
    if (isOpen) cancel();
    else startAdd();
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const body: Partial<AdminExternalService> = {
      customer_slug: form.customer_slug || null,
      project: form.project,
      platform: form.platform,
      name: form.name,
      description: form.description || null,
      url: form.url || null,
      cost_monthly_eur: form.cost_monthly_eur
        ? Number(form.cost_monthly_eur)
        : null,
    };
    try {
      if (editingId !== null) {
        await update.mutateAsync({ id: editingId, body });
      } else {
        await create.mutateAsync(body);
      }
      cancel();
    } catch {
      // errors handled by mutation's onError / sonner
    }
  }

  return {
    list,
    customers,
    del,
    form,
    setForm,
    isOpen,
    isEditing,
    startEdit,
    toggle,
    cancel,
    submit,
  };
}
