/** Auth state — probes a protected endpoint to verify the session,
 * redirects to /login on UnauthorizedError. /api/v1/health is unauthed
 * so we can't use it as a probe; /api/v1/customers requires auth and is
 * cheap.
 */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, UnauthorizedError } from "@/api/client";

export function useRequireAuth() {
  const location = useLocation();
  const navigate = useNavigate();
  const [authed, setAuthed] = useState<boolean | null>(null);

  // /api/v1/customers requires auth — if it returns 200 we're logged in.
  // If 401, navigate to /login keeping the current path so we can return.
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
    } else if (probe.data !== undefined) {
      setAuthed(true);
    }
  }, [probe.isLoading, probe.error, probe.data, navigate, location.pathname]);

  return { authed, isLoading: probe.isLoading };
}
