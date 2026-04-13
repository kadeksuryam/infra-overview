import { Button } from "@/components/Button";
import { useState } from "react";

import {
  useAdminCustomers,
  useCreateAdminCustomer,
  useDeleteAdminCustomer,
  useUpdateAdminCustomer,
} from "@/api/queries";
import { useToast } from "@/components/Toast";
import type { AdminCustomer } from "@/types";

interface ProbeEndpoint {
  target: string;
  module: "http_2xx" | "tcp_connect" | "icmp";
  hostname?: string;
  project?: string;
  env?: string;
  service?: string;
}

interface FormState {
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

const _empty: FormState = {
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

function _autoSlug(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/^-|-$/g, "");
}

export function CustomersTab() {
  const list = useAdminCustomers();
  const create = useCreateAdminCustomer();
  const update = useUpdateAdminCustomer();
  const del = useDeleteAdminCustomer();
  const toast = useToast();

  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<FormState>(_empty);
  const [slugTouched, setSlugTouched] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function startAdd() {
    setForm(_empty);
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
      // Tokens are encrypted at rest — empty input means "leave unchanged"
      prometheus_token: "",
      grafana_url: c.grafana_url ?? "",
      grafana_dashboard_uid: c.grafana_dashboard_uid || "node-exporter",
      uptime_kuma_url: c.uptime_kuma_url ?? "",
      uptime_kuma_api_key: "",
      healthcheck_timeout: c.healthcheck_timeout || 5,
      healthcheck_endpoints: [],
    });
    setEditingId(c.id);
    setSlugTouched(true); // editing — don't auto-generate slug
    setAdding(false);
    setError(null);
  }

  function cancel() {
    setAdding(false);
    setEditingId(null);
    setError(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    // Build the payload — only include token/api_key if non-empty so edit
    // mode preserves existing encrypted values when the user leaves them blank.
    const body: Record<string, unknown> = {
      name: form.name.trim(),
      slug: form.slug.trim(),
      prometheus_url: form.prometheus_url.trim() || null,
      grafana_url: form.grafana_url.trim() || null,
      grafana_dashboard_uid:
        form.grafana_dashboard_uid.trim() || "node-exporter",
      uptime_kuma_url: form.uptime_kuma_url.trim() || null,
      healthcheck_timeout: form.healthcheck_timeout,
    };
    if (form.prometheus_token.trim()) {
      body.prometheus_token = form.prometheus_token.trim();
    }
    if (form.uptime_kuma_api_key.trim()) {
      body.uptime_kuma_api_key = form.uptime_kuma_api_key.trim();
    }
    // Always send endpoints — empty list = clear, populated = replace.
    body.healthcheck_endpoints = form.healthcheck_endpoints.filter(
      (ep) => ep.target.trim(),
    );

    try {
      if (editingId !== null) {
        await update.mutateAsync({ id: editingId, body });
        toast.success(`Updated ${form.name}`);
      } else {
        await create.mutateAsync(body);
        toast.success(`Created ${form.name}`);
      }
      cancel();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Save failed";
      setError(msg);
      toast.error(msg);
    }
  }

  function addEndpoint() {
    setForm({
      ...form,
      healthcheck_endpoints: [
        ...form.healthcheck_endpoints,
        { target: "", module: "http_2xx" },
      ],
    });
  }

  function updateEndpoint(idx: number, patch: Partial<ProbeEndpoint>) {
    setForm({
      ...form,
      healthcheck_endpoints: form.healthcheck_endpoints.map((ep, i) =>
        i === idx ? { ...ep, ...patch } : ep,
      ),
    });
  }

  function removeEndpoint(idx: number) {
    setForm({
      ...form,
      healthcheck_endpoints: form.healthcheck_endpoints.filter((_, i) => i !== idx),
    });
  }

  const showForm = adding || editingId !== null;

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">Customers</h2>
        <button
          onClick={() => (showForm ? cancel() : startAdd())}
          
        >
          {showForm ? "Cancel" : "+ Add"}
        </button>
      </div>

      {showForm && (
        <form
          onSubmit={submit}
          className="rounded-lg border border-border bg-surface p-4 mb-3 space-y-4"
        >
          <h3 className="font-semibold text-sm">
            {editingId ? "Edit customer" : "Add customer"}
          </h3>

          <div className="grid grid-cols-2 gap-2">
            <Field
              label="Name"
              value={form.name}
              required
              onChange={(v) =>
                setForm({
                  ...form,
                  name: v,
                  slug: editingId === null && !slugTouched ? _autoSlug(v) : form.slug,
                })
              }
            />
            <Field
              label="Slug"
              value={form.slug}
              required
              mono
              onChange={(v) => {
                setSlugTouched(true);
                setForm({ ...form, slug: v });
              }}
            />
          </div>

          <details open={!!form.prometheus_url}>
            <summary className="cursor-pointer text-sm font-semibold">
              Prometheus
            </summary>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <Field
                label="URL"
                value={form.prometheus_url}
                onChange={(v) => setForm({ ...form, prometheus_url: v })}
              />
              <Field
                label="Bearer token"
                value={form.prometheus_token}
                type="password"
                placeholder={editingId ? "(unchanged)" : ""}
                onChange={(v) => setForm({ ...form, prometheus_token: v })}
              />
            </div>
          </details>

          <details open={!!form.grafana_url}>
            <summary className="cursor-pointer text-sm font-semibold">
              Grafana
            </summary>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <Field
                label="URL"
                value={form.grafana_url}
                onChange={(v) => setForm({ ...form, grafana_url: v })}
              />
              <Field
                label="Dashboard UID"
                value={form.grafana_dashboard_uid}
                onChange={(v) => setForm({ ...form, grafana_dashboard_uid: v })}
              />
            </div>
          </details>

          <details open={!!form.uptime_kuma_url}>
            <summary className="cursor-pointer text-sm font-semibold">
              Uptime Kuma
            </summary>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <Field
                label="URL"
                value={form.uptime_kuma_url}
                onChange={(v) => setForm({ ...form, uptime_kuma_url: v })}
              />
              <Field
                label="API key"
                value={form.uptime_kuma_api_key}
                type="password"
                placeholder={editingId ? "(unchanged)" : ""}
                onChange={(v) => setForm({ ...form, uptime_kuma_api_key: v })}
              />
            </div>
          </details>

          <details open={form.healthcheck_endpoints.length > 0}>
            <summary className="cursor-pointer text-sm font-semibold">
              Probe targets ({form.healthcheck_endpoints.length})
            </summary>
            <div className="space-y-2 mt-2">
              {form.healthcheck_endpoints.map((ep, idx) => (
                <div
                  key={idx}
                  className="grid grid-cols-12 gap-2 items-end p-2 rounded border border-border bg-bg"
                >
                  <div className="col-span-5">
                    <Field
                      label="Target"
                      value={ep.target}
                      mono
                      onChange={(v) => updateEndpoint(idx, { target: v })}
                      placeholder="https://app/health or 10.0.0.1:5432"
                    />
                  </div>
                  <div className="col-span-2">
                    <label className="block text-xs uppercase text-muted">
                      Module
                    </label>
                    <select
                      value={ep.module}
                      onChange={(e) =>
                        updateEndpoint(idx, {
                          module: e.target.value as ProbeEndpoint["module"],
                        })
                      }
                      className="mt-0.5 w-full rounded border border-border bg-bg px-2 py-2 text-sm"
                    >
                      <option value="http_2xx">http_2xx</option>
                      <option value="tcp_connect">tcp_connect</option>
                      <option value="icmp">icmp</option>
                    </select>
                  </div>
                  <div className="col-span-2">
                    <Field
                      label="Project"
                      value={ep.project ?? ""}
                      onChange={(v) => updateEndpoint(idx, { project: v })}
                    />
                  </div>
                  <div className="col-span-2">
                    <Field
                      label="Env"
                      value={ep.env ?? ""}
                      onChange={(v) => updateEndpoint(idx, { env: v })}
                    />
                  </div>
                  <button
                    type="button"
                    onClick={() => removeEndpoint(idx)}
                    className="text-red text-lg leading-none px-2 hover:bg-red/10 rounded"
                    aria-label="Remove endpoint"
                  >
                    ×
                  </button>
                </div>
              ))}
              <button
                type="button"
                onClick={addEndpoint}
                className="text-sm text-accent hover:underline"
              >
                + Add probe target
              </button>
            </div>
          </details>

          <details>
            <summary className="cursor-pointer text-sm font-semibold">
              Healthcheck timeout
            </summary>
            <Field
              label="Seconds"
              value={String(form.healthcheck_timeout)}
              type="number"
              onChange={(v) =>
                setForm({ ...form, healthcheck_timeout: Number(v) || 5 })
              }
            />
          </details>

          {error && <div className="text-red text-sm">{error}</div>}

          <div className="flex gap-2 pt-2">
            <Button
              type="submit"
              disabled={create.isPending || update.isPending}
              variant="primary"
            >
              {create.isPending || update.isPending
                ? "Saving…"
                : editingId
                  ? "Update"
                  : "Save"}
            </Button>
            <Button
              type="button"
              onClick={cancel}
              variant="default"
            >
              Cancel
            </Button>
          </div>
        </form>
      )}

      <div className="rounded-lg border border-border bg-surface overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-muted bg-bg">
            <tr>
              <th className="px-3 py-2 text-left">Name</th>
              <th className="px-3 py-2 text-left">Slug</th>
              <th className="px-3 py-2 text-left">Prometheus</th>
              <th className="px-3 py-2 text-left">Grafana</th>
              <th className="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            {(list.data?.items ?? []).map((c) => (
              <tr key={c.id} className="border-t border-border">
                <td className="px-3 py-2">{c.name}</td>
                <td className="px-3 py-2 font-mono text-muted">{c.slug}</td>
                <td className="px-3 py-2 text-muted truncate max-w-xs">
                  {c.prometheus_url ?? "—"}
                </td>
                <td className="px-3 py-2 text-muted truncate max-w-xs">
                  {c.grafana_url ?? "—"}
                </td>
                <td className="px-3 py-2 text-right space-x-2">
                  <Button
                    onClick={() => startEdit(c)}
                    variant="ghost" className="!p-0 !min-h-0 text-sm text-accent"
                  >
                    Edit
                  </Button>
                  <Button
                    onClick={() => {
                      if (confirm(`Delete ${c.name}?`)) {
                        del.mutate(c.id, {
                          onSuccess: () => toast.success(`Deleted ${c.name}`),
                          onError: () => toast.error(`Delete failed`),
                        });
                      }
                    }}
                    variant="danger" className="!p-0 !border-0 !min-h-0 text-sm"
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

function Field({
  label,
  value,
  onChange,
  required,
  type = "text",
  mono,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  required?: boolean;
  type?: string;
  mono?: boolean;
  placeholder?: string;
}) {
  return (
    <label className="block text-sm">
      <span className="text-xs uppercase text-muted">{label}</span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        required={required}
        type={type}
        placeholder={placeholder}
        className={
          "mt-0.5 w-full rounded border border-border bg-bg px-3 py-2 " +
          (mono ? "font-mono" : "")
        }
      />
    </label>
  );
}
