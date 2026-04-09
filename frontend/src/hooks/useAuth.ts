/** Auth state — checks `/api/v1/health` to verify the session, redirects
 * to /login on UnauthorizedError.
 *
 * The auth model is "session cookie + bearer token" — both flows just
 * call API endpoints; an UnauthorizedError thrown by the fetch client is
 * the signal to send the user to /login.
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
