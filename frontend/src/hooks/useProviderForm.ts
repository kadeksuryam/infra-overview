/** Provider add/edit form logic — extracted from Providers.tsx */
import { useState } from "react";

import {
  useAdminCustomers,
  useAdminProviders,
  useCreateAdminProvider,
  useDeleteAdminProvider,
  useTestProvider,
  useTriggerSync,
  useUpdateAdminProvider,
} from "@/api/queries";
import type { AdminProvider } from "@/types";

interface ProviderFormValues {
  type: string;
  name: string;
  customerSlug: string;
  creds: Record<string, string>;
}

export function useProviderForm() {
  const list = useAdminProviders();
  const customers = useAdminCustomers();
  const create = useCreateAdminProvider();
  const update = useUpdateAdminProvider();
  const del = useDeleteAdminProvider();
  const test = useTestProvider();
  const sync = useTriggerSync();

  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<ProviderFormValues>({
    type: "hetzner_cloud",
    name: "",
    customerSlug: "",
    creds: {},
  });
  const [error, setError] = useState<string | null>(null);

  const isOpen = adding || editingId !== null;
  const isEditing = editingId !== null;

  function startAdd() {
    setForm({ type: "hetzner_cloud", name: "", customerSlug: "", creds: {} });
    setAdding(true);
    setEditingId(null);
    setError(null);
    test.reset();
  }

  function startEdit(p: AdminProvider) {
    setForm({
      type: p.type,
      name: p.name,
      customerSlug: p.customer_slug ?? "",
      creds: {},
    });
    setEditingId(p.id);
    setAdding(false);
    setError(null);
    test.reset();
  }

  function cancel() {
    setAdding(false);
    setEditingId(null);
    setError(null);
    test.reset();
  }

  function toggle() {
    if (isOpen) cancel();
    else startAdd();
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const body: Record<string, unknown> = {
      type: form.type,
      name: form.name.trim(),
      customer_slug: form.customerSlug || null,
    };
    const filledCreds = Object.fromEntries(
      Object.entries(form.creds).filter(([, v]) => v.trim()),
    );
    if (Object.keys(filledCreds).length > 0) {
      body.credentials = filledCreds;
    }
    try {
      if (editingId !== null) {
        await update.mutateAsync({ id: editingId, body });
      } else {
        body.credentials = filledCreds;
        await create.mutateAsync(body);
      }
      cancel();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Save failed");
    }
  }

  return {
    list,
    customers,
    del,
    test,
    sync,
    form,
    setForm,
    error,
    isOpen,
    isEditing,
    startEdit,
    toggle,
    cancel,
    submit,
  };
}
