/** Customer add/edit form logic — extracted from Customers.tsx */
import { useState } from "react";

import {
  useAdminCustomers,
  useCreateAdminCustomer,
  useDeleteAdminCustomer,
  useUpdateAdminCustomer,
} from "@/api/queries";
import type { AdminCustomer } from "@/types";

interface ProbeEndpoint {
  target: string;
  module: "http_2xx" | "tcp_connect" | "icmp";
  hostname?: string;
  project?: string;
  env?: string;
  service?: string;
}

export interface CustomerFormValues {
  name: string;
  slug: string;
  prometheus_url: string;
  prometheus_token: string;
  grafana_url: string;
  grafana_dashboard_uid: string;
  uptime_kuma_url: string;
  uptime_kuma_api_key: string;
  healthcheck_timeout: number;
  healthcheck_endpoints: ProbeEndpoint[];
}

const EMPTY: CustomerFormValues = {
  name: "",
  slug: "",
  prometheus_url: "",
  prometheus_token: "",
  grafana_url: "",
  grafana_dashboard_uid: "node-exporter",
  uptime_kuma_url: "",
  uptime_kuma_api_key: "",
  healthcheck_timeout: 5,
  healthcheck_endpoints: [],
};

export function autoSlug(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/^-|-$/g, "");
}

export function useCustomerForm() {
  const list = useAdminCustomers();
  const create = useCreateAdminCustomer();
  const update = useUpdateAdminCustomer();
  const del = useDeleteAdminCustomer();

  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<CustomerFormValues>(EMPTY);
  const [slugTouched, setSlugTouched] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isOpen = adding || editingId !== null;
  const isEditing = editingId !== null;

  function startAdd() {
    setForm(EMPTY);
    setSlugTouched(false);
    setAdding(true);
    setEditingId(null);
    setError(null);
  }

  function startEdit(c: AdminCustomer) {
    setForm({
      name: c.name,
      slug: c.slug,
      prometheus_url: c.prometheus_url ?? "",
      prometheus_token: "",
      grafana_url: c.grafana_url ?? "",
      grafana_dashboard_uid: c.grafana_dashboard_uid || "node-exporter",
      uptime_kuma_url: c.uptime_kuma_url ?? "",
      uptime_kuma_api_key: "",
      healthcheck_timeout: c.healthcheck_timeout || 5,
      healthcheck_endpoints: [],
    });
    setEditingId(c.id);
    setSlugTouched(true);
    setAdding(false);
    setError(null);
  }

  function cancel() {
    setAdding(false);
    setEditingId(null);
    setError(null);
  }

  function toggle() {
    if (isOpen) cancel();
    else startAdd();
  }

  function setName(v: string) {
    setForm((f) => ({
      ...f,
      name: v,
      slug: !isEditing && !slugTouched ? autoSlug(v) : f.slug,
    }));
  }

  function setSlug(v: string) {
    setSlugTouched(true);
    setForm((f) => ({ ...f, slug: v }));
  }

  function addEndpoint() {
    setForm((f) => ({
      ...f,
      healthcheck_endpoints: [
        ...f.healthcheck_endpoints,
        { target: "", module: "http_2xx" },
      ],
    }));
  }

  function updateEndpoint(idx: number, patch: Partial<ProbeEndpoint>) {
    setForm((f) => ({
      ...f,
      healthcheck_endpoints: f.healthcheck_endpoints.map((ep, i) =>
        i === idx ? { ...ep, ...patch } : ep,
      ),
    }));
  }

  function removeEndpoint(idx: number) {
    setForm((f) => ({
      ...f,
      healthcheck_endpoints: f.healthcheck_endpoints.filter((_, i) => i !== idx),
    }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    const body: Record<string, unknown> = {
      name: form.name.trim(),
      slug: form.slug.trim(),
      prometheus_url: form.prometheus_url.trim() || null,
      grafana_url: form.grafana_url.trim() || null,
      grafana_dashboard_uid: form.grafana_dashboard_uid.trim() || "node-exporter",
      uptime_kuma_url: form.uptime_kuma_url.trim() || null,
      healthcheck_timeout: form.healthcheck_timeout,
    };
    if (form.prometheus_token.trim()) body.prometheus_token = form.prometheus_token.trim();
    if (form.uptime_kuma_api_key.trim()) body.uptime_kuma_api_key = form.uptime_kuma_api_key.trim();
    body.healthcheck_endpoints = form.healthcheck_endpoints.filter((ep) => ep.target.trim());

    try {
      if (editingId !== null) {
        await update.mutateAsync({ id: editingId, body });
      } else {
        await create.mutateAsync(body);
      }
      cancel();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Save failed");
    }
  }

  return {
    list,
    del,
    form,
    setForm,
    error,
    isOpen,
    isEditing,
    startEdit,
    toggle,
    cancel,
    submit,
    setName,
    setSlug,
    addEndpoint,
    updateEndpoint,
    removeEndpoint,
  };
}
