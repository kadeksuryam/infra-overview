/** Auth gate — uses the shared useAuthProbe() hook from queries.ts.
 *
 * Non-401 errors do NOT block the app — the user sees per-page errors
 * instead of a permanent "Loading…" screen.
 */
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { useAuthProbe } from "@/api/queries";
import { UnauthorizedError } from "@/api/client";

export function useRequireAuth() {
  const location = useLocation();
  const navigate = useNavigate();
  const [authed, setAuthed] = useState<boolean | null>(null);

  const probe = useAuthProbe();

  useEffect(() => {
    if (probe.isLoading) return;
    if (probe.error instanceof UnauthorizedError) {
      setAuthed(false);
      navigate(`/login?next=${encodeURIComponent(location.pathname)}`, {
        replace: true,
      });
      return;
    }
    if (probe.data !== undefined || probe.error) {
      setAuthed(true);
    }
  }, [probe.isLoading, probe.error, probe.data, navigate, location.pathname]);

  return { authed, isLoading: probe.isLoading };
}
