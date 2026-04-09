/**
 * Integration tests that mount the real App with a mocked fetch and
 * exercise every page. These catch runtime React errors — broken hooks,
 * missing providers, null-access crashes, etc. — that tsc + bundle
 * inspection can't see.
 *
 * Every route renders through the full provider stack (QueryClient,
 * ToastProvider, ErrorBoundary, BrowserRouter, ProtectedShell).
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";

import { App } from "./App";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ToastProvider } from "./components/Toast";

// ---------------------------------------------------------------------------
// Mock backend — every URL the frontend might hit returns a canned JSON
// payload. Keeps tests hermetic and fast.
// ---------------------------------------------------------------------------

type FetchImpl = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

function _json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function _makeFetch(routes: Record<string, unknown>): FetchImpl {
  return async (input, init) => {
    const url =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.pathname + input.search
          : input.url;
    const path = url.replace(/\?.*$/, "");
    const method = init?.method ?? "GET";

    // 401 route (used in one test)
    if (routes["__401__"]) {
      return new Response(JSON.stringify({ detail: "Authentication required" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    }

    // login endpoint - accept any POST
    if (path === "/login" && method === "POST") {
      return _json({ ok: true, csrfToken: "test-csrf" });
    }

    // direct match
    if (path in routes) return _json(routes[path]);

    // prefix match for detail endpoints (/api/v1/customers/foo, /api/v1/servers/bar, etc)
    for (const key of Object.keys(routes)) {
      if (key.endsWith("/:slug") && path.startsWith(key.replace("/:slug", "/"))) {
        return _json(routes[key]);
      }
    }

    // Default empty paginated response
    return _json({ items: [], total: 0, total_filtered: 0, limit: 50, offset: 0 });
  };
}

const _DEFAULT_ROUTES = {
  "/api/v1/health": {
    status: "ok",
    last_updated: "2026-04-09T12:00:00Z",
    scheduler_running: false,
  },
  "/api/v1/sync-status": {
    syncing: false,
    last_updated: "2026-04-09T12:00:00Z",
  },
  "/api/v1/customers": {
    items: [
      {
        name: "Acme",
        slug: "acme",
        project_count: 1,
        server_count: 2,
        running_count: 2,
        providers: ["hetzner_cloud"],
        total_cost_monthly_eur: 42.5,
      },
    ],
    total: 1,
    total_filtered: 1,
    limit: 50,
    offset: 0,
  },
  "/api/v1/customers/:slug": {
    name: "Acme",
    slug: "acme",
    projects: [
      {
        name: "prod",
        customer: "acme",
        servers: [
          {
            hostname: "app-1",
            project: "prod",
            environment: "prod",
            provider: "hetzner_cloud",
            status: "running",
            ip_public: "1.2.3.4",
            ip_private: null,
            ip_wireguard: null,
            server_type: "cx22",
            location: "fsn1",
            location_city: "Falkenstein",
            location_country: "DE",
            network_zone: "eu-central",
            cpu_cores: 2,
            ram_gb: 4,
            disk_gb: 40,
            included_traffic_gb: null,
            outgoing_traffic_gb: null,
            current_usage_eur: null,
            roles: [],
            containers: [],
            health_checks: [],
            resources: [],
            metrics: null,
            cost_monthly_eur: 4,
            cost_currency: "EUR",
            cost_model: null,
            last_seen: "2026-04-09T12:00:00Z",
            created: null,
          },
        ],
        resources: [],
        external_services: [],
        total_cost_monthly_eur: 4,
      },
    ],
    total_cost_monthly_eur: 4,
  },
  "/api/v1/servers/:slug": {
    hostname: "app-1",
    project: "prod",
    environment: "prod",
    provider: "hetzner_cloud",
    status: "running",
    ip_public: "1.2.3.4",
    ip_private: null,
    ip_wireguard: null,
    server_type: "cx22",
    location: "fsn1",
    location_city: "Falkenstein",
    location_country: "DE",
    network_zone: "eu-central",
    cpu_cores: 2,
    ram_gb: 4,
    disk_gb: 40,
    included_traffic_gb: null,
    outgoing_traffic_gb: null,
    current_usage_eur: null,
    roles: [],
    containers: [],
    health_checks: [],
    resources: [],
    metrics: null,
    cost_monthly_eur: 4,
    cost_currency: "EUR",
    cost_model: null,
    last_seen: "2026-04-09T12:00:00Z",
    created: null,
    customer: "acme",
    optimization: null,
    utilization: null,
    trends: [],
    trends_updated_at: null,
    uptime_data: [],
    recent_incidents: [],
    grafana_url: null,
    grafana_dashboard_uid: "node-exporter",
  },
  "/api/v1/providers": [
    { provider: "hetzner_cloud", server_count: 2, resource_count: 0 },
  ],
  "/api/v1/servers": {
    items: [],
    total: 0,
    total_filtered: 0,
    limit: 200,
    offset: 0,
  },
  "/api/v1/optimizations": {
    items: [],
    total: 0,
    total_filtered: 0,
    limit: 200,
    offset: 0,
  },
  "/api/v1/trends": {
    items: [],
    total: 0,
    total_filtered: 0,
    limit: 50,
    offset: 0,
  },
  "/api/v1/admin/customers": { items: [] },
  "/api/v1/admin/providers": { items: [] },
  "/api/v1/admin/static-hosts": { items: [] },
  "/api/v1/admin/external-services": { items: [] },
  "/api/v1/admin/cost-overrides": { items: [] },
  "/api/v1/admin/server-types": { items: [] },
};

function renderAt(initialPath: string, routes: Record<string, unknown> = _DEFAULT_ROUTES) {
  globalThis.fetch = _makeFetch(routes) as typeof fetch;
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return render(
    <ErrorBoundary>
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <MemoryRouter initialEntries={[initialPath]}>
            <App />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    </ErrorBoundary>,
  );
}

// Pipe console.error into test failures so a React runtime error in a
// component makes the test fail loudly.
let _consoleErrors: unknown[] = [];
const _origError = console.error;

beforeEach(() => {
  _consoleErrors = [];
  console.error = (...args: unknown[]) => {
    _consoleErrors.push(args);
    _origError(...args);
  };
});
afterEach(() => {
  console.error = _origError;
  vi.restoreAllMocks();
});

function _expectNoReactErrors() {
  // React's "key warnings" are annoying but not fatal; treat actual errors
  // as failures.
  const real = _consoleErrors.filter((args) => {
    const first = (args as unknown[])[0];
    return typeof first === "string" && /error|invariant|threw/i.test(first);
  });
  expect(real).toEqual([]);
}

// ---------------------------------------------------------------------------
// Route-by-route render tests
// ---------------------------------------------------------------------------

describe("App routes render without runtime errors", () => {
  it("/ renders the dashboard and shows customer data", async () => {
    renderAt("/");
    await waitFor(() => {
      expect(screen.getByText("Acme")).toBeInTheDocument();
    });
    expect(screen.getByText("Dashboard")).toBeInTheDocument();
    _expectNoReactErrors();
  });

  it("/customer/acme renders the customer detail", async () => {
    renderAt("/customer/acme");
    await waitFor(() => {
      expect(screen.getByText("prod")).toBeInTheDocument();
    });
    expect(screen.getByText("app-1")).toBeInTheDocument();
    _expectNoReactErrors();
  });

  it("/server/app-1 renders the server detail", async () => {
    renderAt("/server/app-1");
    await waitFor(() => {
      expect(screen.getByText("app-1")).toBeInTheDocument();
    });
    _expectNoReactErrors();
  });

  it("/optimizations renders with empty state", async () => {
    renderAt("/optimizations");
    await waitFor(() => {
      expect(screen.getByText("No optimization suggestions.")).toBeInTheDocument();
    });
    expect(screen.getByText("Capacity warnings")).toBeInTheDocument();
    _expectNoReactErrors();
  });

  // Settings tabs use role=heading for the section title — the nav links
  // repeat the label, so getByText is ambiguous. Use the h2 heading instead.
  it("/settings/customers renders the customers tab", async () => {
    renderAt("/settings/customers");
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { level: 2, name: "Customers" }),
      ).toBeInTheDocument();
    });
    _expectNoReactErrors();
  });

  it("/settings/providers renders the providers tab", async () => {
    renderAt("/settings/providers");
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { level: 2, name: "Providers" }),
      ).toBeInTheDocument();
    });
    expect(screen.getByText("Sync now")).toBeInTheDocument();
    _expectNoReactErrors();
  });

  it("/settings/static-hosts renders", async () => {
    renderAt("/settings/static-hosts");
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { level: 2, name: "Static Hosts" }),
      ).toBeInTheDocument();
    });
    _expectNoReactErrors();
  });

  it("/settings/external-services renders", async () => {
    renderAt("/settings/external-services");
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { level: 2, name: "External Services" }),
      ).toBeInTheDocument();
    });
    _expectNoReactErrors();
  });

  it("/settings/server-types renders", async () => {
    renderAt("/settings/server-types");
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { level: 2, name: "Server Types" }),
      ).toBeInTheDocument();
    });
    _expectNoReactErrors();
  });

  it("/settings/cost-overrides renders", async () => {
    renderAt("/settings/cost-overrides");
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { level: 2, name: "Cost Overrides" }),
      ).toBeInTheDocument();
    });
    _expectNoReactErrors();
  });

  it("/login renders the login form", async () => {
    renderAt("/login");
    await waitFor(() => {
      expect(screen.getByPlaceholderText("Password")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /sign in/i })).toBeInTheDocument();
    _expectNoReactErrors();
  });

  it("/nonsense-path renders the 404", async () => {
    renderAt("/nonsense-path");
    await waitFor(() => {
      expect(screen.getByText(/page not found/i)).toBeInTheDocument();
    });
    _expectNoReactErrors();
  });
});

describe("Auth redirect flow", () => {
  it("redirects to /login when the auth probe returns 401", async () => {
    renderAt("/", { __401__: true });
    await waitFor(() => {
      expect(screen.getByPlaceholderText("Password")).toBeInTheDocument();
    });
    _expectNoReactErrors();
  });
});
