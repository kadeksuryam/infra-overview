/** Top-level shell — header with logo, nav, sync, theme toggle, logout. */
import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { api } from "@/api/client";
import { useHealth, useRefresh, useSyncStatus } from "@/api/queries";
import { useToast } from "@/components/Toast";
import { freshnessLabel } from "@/lib/format";
import { useTheme } from "@/hooks/useTheme";

export function Layout() {
  const navigate = useNavigate();
  const theme = useTheme();
  const toast = useToast();
  const health = useHealth();
  const refresh = useRefresh();

  // Local "polling active" flag so the button UI reacts immediately on click,
  // without waiting up to 30s for the next useHealth refetch to pick up
  // scheduler_running=true. Cleared when sync-status says syncing=false.
  const [pollingUntil, setPollingUntil] = useState<number | null>(null);
  const isPolling = pollingUntil !== null && Date.now() < pollingUntil;

  const sync = useSyncStatus({
    refetchInterval: isPolling || health.data?.scheduler_running ? 3000 : false,
  });

  // Stop polling once the server confirms syncing=false AND we've seen at
  // least one poll after click (otherwise we'd stop on the very first poll
  // before the background thread has started).
  const lastUpdatedRef = useRef<string | null>(null);
  useEffect(() => {
    if (!isPolling) return;
    if (sync.data && sync.data.syncing === false) {
      const now = sync.data.last_updated;
      if (lastUpdatedRef.current === null) {
        lastUpdatedRef.current = now ?? "";
        return;
      }
      if (now !== lastUpdatedRef.current) {
        setPollingUntil(null);
        lastUpdatedRef.current = null;
        toast.success("Sync finished");
      }
    }
  }, [sync.data, isPolling, toast]);

  // Hard timeout so polling can't get stuck.
  useEffect(() => {
    if (pollingUntil === null) return;
    const remaining = pollingUntil - Date.now();
    if (remaining <= 0) return;
    const t = setTimeout(() => setPollingUntil(null), remaining);
    return () => clearTimeout(t);
  }, [pollingUntil]);

  const logout = useMutation({
    mutationFn: () => api.post<void>("/logout"),
    onSuccess: () => navigate("/login", { replace: true }),
  });

  const showSyncing = sync.data?.syncing || isPolling;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-50 border-b border-border bg-bg/95 backdrop-blur">
        <div className="mx-auto max-w-screen-2xl flex items-center gap-6 px-4 h-14">
          <Link to="/" className="font-semibold text-text">
            ⬡ Infrastructure Overview
          </Link>
          <nav className="flex items-center gap-4 text-sm">
            {[
              { to: "/", label: "Dashboard", end: true },
              { to: "/optimizations", label: "Optimizations" },
              { to: "/settings", label: "Settings" },
            ].map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  isActive ? "text-text font-medium" : "text-muted hover:text-text"
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            <span className="text-muted" title={health.data?.last_updated ?? "never"}>
              {freshnessLabel(health.data?.last_updated)}
            </span>
            <button
              onClick={() => {
                lastUpdatedRef.current = sync.data?.last_updated ?? null;
                // 120s hard cap on polling — a full cycle should never take
                // longer than the scheduler's 60s-per-connector timeout.
                setPollingUntil(Date.now() + 120_000);
                refresh.mutate(undefined, {
                  onSuccess: () => toast.success("Refresh triggered"),
                  onError: () => {
                    setPollingUntil(null);
                    toast.error("Refresh failed");
                  },
                });
              }}
              disabled={refresh.isPending || showSyncing}
              className="rounded border border-border px-2 py-1 hover:bg-surface disabled:opacity-50"
              title="Trigger a sync now"
            >
              {showSyncing ? "Syncing…" : "Sync"}
            </button>
            <button
              onClick={theme.toggle}
              className="rounded border border-border px-2 py-1 hover:bg-surface"
              aria-label="Toggle theme"
            >
              {theme.value === "dark" ? "☾" : "☀"}
            </button>
            <button
              onClick={() => logout.mutate()}
              className="rounded border border-border px-2 py-1 hover:bg-surface"
            >
              Log out
            </button>
          </div>
        </div>
      </header>
      <main className="flex-1 mx-auto w-full max-w-screen-2xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
