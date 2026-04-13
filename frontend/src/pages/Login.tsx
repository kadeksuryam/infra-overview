import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { api, ApiError } from "@/api/client";

/**
 * Validate the ?next= redirect target so an attacker can't trick a user
 * into landing on an external URL via a crafted login link. Only
 * in-app paths starting with a single `/` (and not `//` or `/\`) are
 * allowed; everything else falls back to `/`.
 */
function _safeNext(raw: string | null): string {
  if (!raw) return "/";
  if (raw[0] !== "/") return "/";
  if (raw.startsWith("//") || raw.startsWith("/\\")) return "/";
  return raw;
}

export function LoginPage() {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = _safeNext(params.get("next"));

  const login = useMutation({
    mutationFn: (pw: string) =>
      api.post<{ ok: boolean; csrfToken: string }>("/login", { password: pw }),
    onSuccess: () => {
      setError(null);
      navigate(next, { replace: true });
    },
    onError: (e: unknown) => {
      const msg = e instanceof ApiError ? e.message : "Login failed";
      setError(msg);
    },
  });

  return (
    <div className="min-h-screen flex items-center justify-center bg-bg p-4">
      <div className="w-full max-w-sm rounded-lg border border-border bg-surface p-6 shadow-lg">
        <h1 className="text-xl font-semibold text-text mb-4">⬡ Infrastructure Overview</h1>
        <p className="text-sm text-muted mb-4">Sign in with the dashboard password.</p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            login.mutate(password);
          }}
          className="space-y-3"
        >
          <input
            type="password"
            autoFocus
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            className="w-full rounded border border-border bg-bg px-2.5 py-2 text-text text-[0.8125rem] focus:outline-none focus:border-accent transition-colors duration-150"
          />
          {error && (
            <div className="rounded border border-red bg-red/10 px-3 py-2 text-sm text-red">
              {error}
            </div>
          )}
          <button
            type="submit"
            disabled={login.isPending}
            className="w-full inline-flex items-center justify-center gap-1.5 rounded px-3.5 py-2 text-[0.8125rem] font-medium bg-accent border border-accent text-white hover:opacity-90 transition-all duration-150 disabled:opacity-50"
          >
            {login.isPending ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
}
