/** Top-level shell — header with logo, nav, sync, theme toggle, logout. */
import { useMutation } from "@tanstack/react-query";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { api } from "@/api/client";
import { useHealth, useRefresh, useSyncStatus } from "@/api/queries";
import { freshnessLabel } from "@/lib/format";
import { useTheme } from "@/hooks/useTheme";

export function Layout() {
  const navigate = useNavigate();
  const theme = useTheme();
  const health = useHealth();
  const sync = useSyncStatus({ refetchInterval: health.data?.scheduler_running ? 3000 : false });
  const refresh = useRefresh();

  const logout = useMutation({
    mutationFn: () => api.post<void>("/logout"),
    onSuccess: () => navigate("/login", { replace: true }),
  });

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
              onClick={() => refresh.mutate()}
              disabled={refresh.isPending || sync.data?.syncing}
              className="rounded border border-border px-2 py-1 hover:bg-surface disabled:opacity-50"
              title="Trigger a sync now"
            >
              {sync.data?.syncing ? "Syncing…" : "Sync"}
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
