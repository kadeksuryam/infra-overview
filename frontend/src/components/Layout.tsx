/** Top-level shell — header matching legacy base.html exactly:
 *  logo, nav links with active pill, search/sync/theme/logout icon buttons. */
import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { api } from "@/api/client";
import { useHealth, useRefresh, useSyncStatus } from "@/api/queries";
import { Button } from "@/components/Button";
import { LogoutIcon, MoonIcon, SunIcon, SyncIcon } from "@/components/Icons";
import { useToast } from "@/components/Toast";
import { freshnessLabel } from "@/lib/format";
import { useTheme } from "@/hooks/useTheme";

export function Layout() {
  const navigate = useNavigate();
  const theme = useTheme();
  const toast = useToast();
  const health = useHealth();
  const refresh = useRefresh();

  const [pollingUntil, setPollingUntil] = useState<number | null>(null);
  const isPolling = pollingUntil !== null && Date.now() < pollingUntil;

  const sync = useSyncStatus({
    refetchInterval: isPolling || health.data?.scheduler_running ? 3000 : false,
  });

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
      {/* Header — matches legacy .site-header */}
      <header className="sticky top-0 z-50 border-b border-border bg-surface">
        <div
          className="mx-auto flex items-center gap-4 px-6 h-[52px]"
          style={{ maxWidth: 1200 }}
        >
          {/* Logo */}
          <Link
            to="/"
            className="flex items-center gap-2 text-text font-semibold text-[0.9375rem] shrink-0"
          >
            <span className="text-lg">⬡</span>
            <span>Infra Overview</span>
          </Link>

          {/* Nav — matches legacy .header-nav .nav-link */}
          <nav className="flex items-center gap-0.5 ml-4">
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
                  "px-3 py-1.5 rounded text-[0.8125rem] font-medium transition-all duration-150 " +
                  (isActive
                    ? "text-text bg-bg"
                    : "text-muted hover:text-text hover:bg-surface-hover")
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>

          {/* Right actions — matches legacy .header-actions */}
          <div className="ml-auto flex items-center gap-2 shrink-0">
            <span
              className="text-xs text-muted whitespace-nowrap"
              title={health.data?.last_updated ?? "never"}
            >
              {freshnessLabel(health.data?.last_updated)}
            </span>

            {/* Theme toggle — icon button like legacy */}
            <Button
              variant="ghost"
              onClick={theme.toggle}
              aria-label="Toggle theme"
              className="!px-1.5 !min-w-8 justify-center"
            >
              {theme.value === "dark" ? <SunIcon /> : <MoonIcon />}
            </Button>

            {/* Sync — icon button like legacy */}
            <Button
              variant="ghost"
              onClick={() => {
                lastUpdatedRef.current = sync.data?.last_updated ?? null;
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
              title="Sync now"
              className="!px-1.5 !min-w-8 justify-center"
            >
              <SyncIcon spinning={showSyncing ?? false} />
            </Button>

            {/* Logout — icon button like legacy */}
            <Button
              variant="ghost"
              onClick={() => logout.mutate()}
              title="Sign out"
              className="!px-1.5 !min-w-8 justify-center"
            >
              <LogoutIcon />
            </Button>
          </div>
        </div>
      </header>

      {/* Main content — matches legacy .container.page-body */}
      <main
        className="flex-1 mx-auto w-full px-6 py-6"
        style={{ maxWidth: 1200 }}
      >
        <Outlet />
      </main>

      {/* spin animation for sync icon */}
      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    </div>
  );
}
