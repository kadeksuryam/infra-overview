/** Static host add/edit form logic — extracted from Misc.tsx */
import { useState } from "react";

import {
  useAdminCustomers,
  useAdminStaticHosts,
  useCreateStaticHost,
  useDeleteStaticHost,
  useUpdateStaticHost,
} from "@/api/queries";
import type { AdminStaticHost } from "@/types";

export interface StaticHostFormValues {
  hostname: string;
  customer_slug: string;
  project: string;
  environment: string;
  provider: string;
  ip: string;
  cost_monthly: string;
}

const EMPTY: StaticHostFormValues = {
  hostname: "",
  customer_slug: "",
  project: "",
  environment: "prod",
  provider: "proxmox",
  ip: "",
  cost_monthly: "",
};

export function useStaticHostForm() {
  const list = useAdminStaticHosts();
  const customers = useAdminCustomers();
  const create = useCreateStaticHost();
  const update = useUpdateStaticHost();
  const del = useDeleteStaticHost();

  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<StaticHostFormValues>(EMPTY);

  const isOpen = adding || editingId !== null;
  const isEditing = editingId !== null;

  function startAdd() {
    setForm(EMPTY);
    setAdding(true);
    setEditingId(null);
  }

  function startEdit(h: AdminStaticHost) {
    setForm({
      hostname: h.hostname,
      customer_slug: h.customer_slug ?? "",
      project: h.project,
      environment: h.environment,
      provider: h.provider,
      ip: h.ip ?? "",
      cost_monthly:
        h.cost_monthly !== null && h.cost_monthly !== undefined
          ? String(h.cost_monthly)
          : "",
    });
    setEditingId(h.id);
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
    const body: Partial<AdminStaticHost> = {
      hostname: form.hostname,
      customer_slug: form.customer_slug || null,
      project: form.project,
      environment: form.environment,
      provider: form.provider,
      ip: form.ip || null,
      cost_monthly: form.cost_monthly ? Number(form.cost_monthly) : null,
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
