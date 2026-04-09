/** Auth state — probes a protected endpoint to verify the session,
 * redirects to /login on UnauthorizedError. /api/v1/health is unauthed
 * so we can't use it as a probe; /api/v1/customers requires auth and is
 * cheap.
 *
 * Non-401 errors (500, network failure) do NOT block the app — we
 * optimistically treat the user as authed so per-page error states can
 * surface the real problem. Otherwise any backend hiccup would leave the
 * user stuck on a permanent "Loading…" screen.
 */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, UnauthorizedError } from "@/api/client";

export function useRequireAuth() {
  const location = useLocation();
  const navigate = useNavigate();
  const [authed, setAuthed] = useState<boolean | null>(null);

  const probe = useQuery({
    queryKey: ["auth-probe"],
    queryFn: () => api.get<unknown>("/api/v1/customers?limit=1"),
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (probe.isLoading) return;
    if (probe.error instanceof UnauthorizedError) {
      setAuthed(false);
      navigate(`/login?next=${encodeURIComponent(location.pathname)}`, {
        replace: true,
      });
      return;
    }
    // Any resolution — success, non-401 error, or a timeout — unblocks the
    // UI. Non-auth failures will re-surface on whichever page the user
    // lands on, instead of locking them out behind a "Loading…" screen.
    if (probe.data !== undefined || probe.error) {
      setAuthed(true);
    }
  }, [probe.isLoading, probe.error, probe.data, navigate, location.pathname]);

  return { authed, isLoading: probe.isLoading };
}
