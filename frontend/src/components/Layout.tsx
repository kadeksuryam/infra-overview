/** Top-level shell — pure view, all logic in hooks. */
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useLogout } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { LogoutIcon, MoonIcon, SunIcon, SyncIcon } from "@/components/Icons";
import { freshnessLabel } from "@/lib/format";
import { useSyncPolling } from "@/hooks/useSyncPolling";
import { useTheme } from "@/hooks/useTheme";

const NAV: { to: string; label: string; end?: boolean }[] = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/optimizations", label: "Optimizations" },
  { to: "/settings", label: "Settings" },
];

export function Layout() {
  const navigate = useNavigate();
  const theme = useTheme();
  const sync = useSyncPolling();
  const logout = useLogout();

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-50 border-b border-border bg-surface">
        <div className="mx-auto flex items-center gap-4 px-6 h-[52px]" style={{ maxWidth: 1200 }}>
          <Link to="/" className="flex items-center gap-2 text-text font-semibold text-[0.9375rem] shrink-0">
            <span className="text-lg">⬡</span>
            <span>Infra Overview</span>
          </Link>

          <nav className="flex items-center gap-0.5 ml-4">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  "px-3 py-1.5 rounded text-[0.8125rem] font-medium transition-all duration-150 " +
                  (isActive ? "text-text bg-bg" : "text-muted hover:text-text hover:bg-surface-hover")
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-2 shrink-0">
            <span className="text-xs text-muted whitespace-nowrap" title={sync.lastUpdated ?? "never"}>
              {freshnessLabel(sync.lastUpdated)}
            </span>

            <Button variant="ghost" onClick={theme.toggle} aria-label="Toggle theme" className="!px-1.5 !min-w-8 justify-center">
              {theme.value === "dark" ? <SunIcon /> : <MoonIcon />}
            </Button>

            <Button
              variant="ghost"
              onClick={sync.triggerSync}
              disabled={sync.isPending || sync.isSyncing}
              title="Sync now"
              className="!px-1.5 !min-w-8 justify-center"
            >
              <SyncIcon spinning={sync.isSyncing} />
            </Button>

            <Button
              variant="ghost"
              onClick={() => logout.mutate(undefined, { onSuccess: () => navigate("/login", { replace: true }) })}
              title="Sign out"
              className="!px-1.5 !min-w-8 justify-center"
            >
              <LogoutIcon />
            </Button>
          </div>
        </div>
      </header>

      <main className="flex-1 mx-auto w-full px-6 py-6" style={{ maxWidth: 1200 }}>
        <Outlet />
      </main>

      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    </div>
  );
}
