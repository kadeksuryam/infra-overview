import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { api, ApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/Input";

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
      <div className="w-full max-w-sm rounded border border-border bg-surface p-6 shadow-lg">
        <h1 className="text-xl font-semibold text-text mb-4">
          ⬡ Infrastructure Overview
        </h1>
        <p className="text-ui text-muted mb-4">
          Sign in with the dashboard password.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            login.mutate(password);
          }}
          className="space-y-3"
        >
          <Input
            type="password"
            autoFocus
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
          />
          {error && (
            <div className="rounded border border-red bg-red/10 px-3 py-2 text-ui text-red">
              {error}
            </div>
          )}
          <Button
            type="submit"
            variant="default"
            disabled={login.isPending}
            className="w-full justify-center"
          >
            {login.isPending ? "Signing in…" : "Sign in"}
          </Button>
        </form>
      </div>
    </div>
  );
}
