import { NavLink, Outlet } from "react-router-dom";

const TABS = [
  { to: "/settings/general", label: "General" },
  { to: "/settings/customers", label: "Customers" },
  { to: "/settings/providers", label: "Providers" },
  { to: "/settings/static-hosts", label: "Static Hosts" },
  { to: "/settings/external-services", label: "External Services" },
  { to: "/settings/server-types", label: "Server Types" },
  { to: "/settings/cost-overrides", label: "Cost Overrides" },
];

export function SettingsPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Settings</h1>
      <nav className="flex flex-wrap gap-1 border-b border-border">
        {TABS.map((t) => (
          <NavLink
            key={t.to}
            to={t.to}
            className={({ isActive }) =>
              "px-3 py-2 text-sm border-b-2 -mb-px " +
              (isActive
                ? "border-accent text-accent"
                : "border-transparent text-muted hover:text-text")
            }
          >
            {t.label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  );
}
