/**
 * Fetch wrapper for the Django backend.
 *
 * - Reads the `csrftoken` cookie and sends it as `X-CSRFToken` on
 *   POST/PUT/DELETE so Django's CsrfViewMiddleware passes.
 * - On 401, throws `UnauthorizedError` so callers can redirect to /login.
 * - All requests are same-origin (Vite proxies /api -> Django in dev,
 *   Django serves the SPA in prod, so cookies just work).
 */

export class ApiError extends Error {
  status: number;
  payload: unknown;

  constructor(status: number, message: string, payload?: unknown) {
    super(message);
    this.status = status;
    this.payload = payload;
  }
}

export class UnauthorizedError extends ApiError {
  constructor(payload?: unknown) {
    super(401, "Authentication required", payload);
  }
}

function getCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]+)`));
  return match ? decodeURIComponent(match[1]) : null;
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  // Send X-CSRFToken even on GET (rare; useful for CSRF bootstrap responses)
  forceCsrf?: boolean;
}

async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = opts.method ?? "GET";
  const headers: Record<string, string> = {
    Accept: "application/json",
  };

  if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  const isMutation = method !== "GET" && method !== "HEAD";
  if (isMutation || opts.forceCsrf) {
    const csrf = getCookie("csrftoken");
    if (csrf) {
      headers["X-CSRFToken"] = csrf;
    }
  }

  const resp = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    signal: opts.signal,
  });

  if (resp.status === 204) {
    return undefined as T;
  }

  let payload: unknown = undefined;
  const ct = resp.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    try {
      payload = await resp.json();
    } catch {
      // ignore — body may be empty
    }
  } else {
    try {
      payload = await resp.text();
    } catch {
      // ignore
    }
  }

  if (!resp.ok) {
    if (resp.status === 401) {
      throw new UnauthorizedError(payload);
    }
    throw new ApiError(
      resp.status,
      typeof payload === "object" && payload && "detail" in (payload as object)
        ? (payload as { detail: string }).detail
        : `HTTP ${resp.status}`,
      payload,
    );
  }

  return payload as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: "POST", body }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),

  /** GET /api/v1/auth/csrf — bootstraps the csrftoken cookie. */
  bootstrapCsrf: () => request<{ csrfToken: string }>("/api/v1/auth/csrf"),

  /** Plain CSV download — used by the servers export button. */
  csvDownload: (path: string) =>
    fetch(path, {
      method: "GET",
      credentials: "same-origin",
      headers: { Accept: "text/csv" },
    }),
};
