/** Provider badge with legacy per-provider color scheme.
 *
 * Colors are co-located here (not in a global CSS file) so the component
 * is self-contained. Exact hex values match the legacy style.css badges.
 */
import { CSSProperties } from "react";

interface BadgeTheme {
  bg: string;
  color: string;
  border: string;
}

const DARK: Record<string, BadgeTheme> = {
  hetzner_cloud: { bg: "#c9372c1a", color: "#ff6b6b", border: "#c9372c33" },
  hetzner_robot: { bg: "#e869061a", color: "#f0a050", border: "#e8690633" },
  proxmox:       { bg: "#e770001a", color: "#f0b050", border: "#e7700033" },
  cloudflare:    { bg: "#f481141a", color: "#f4a261", border: "#f4811433" },
  mailgun:       { bg: "#a800101a", color: "#ff6b8a", border: "#a8001033" },
  manual:        { bg: "#30363d",   color: "#8b949e", border: "#30363d" },
};

// Light mode overrides — only the providers that differ
const LIGHT: Record<string, BadgeTheme> = {
  hetzner_cloud: { bg: "#c9372c15", color: "#c9372c", border: "#c9372c33" },
  hetzner_robot: { bg: "#c9510c15", color: "#c9510c", border: "#c9510c33" },
  proxmox:       { bg: "#c9510c15", color: "#b35900", border: "#b3590033" },
  cloudflare:    { bg: "#cf4e0015", color: "#cf4e00", border: "#cf4e0033" },
  mailgun:       { bg: "#cf222e15", color: "#cf222e", border: "#cf222e33" },
  manual:        { bg: "#eaeef2",   color: "#656d76", border: "#d0d7de" },
};

const LABELS: Record<string, string> = {
  hetzner_cloud: "Hetzner Cloud",
  hetzner_robot: "Hetzner Robot",
  cloudflare: "Cloudflare",
  proxmox: "Proxmox",
  manual: "Manual",
  mailgun: "Mailgun",
};

export function ProviderBadge({ provider }: { provider: string }) {
  const isDark =
    typeof document !== "undefined" &&
    document.documentElement.dataset.theme !== "light";

  const theme = (isDark ? DARK : LIGHT)[provider] ??
    (isDark ? DARK.manual : LIGHT.manual);

  const style: CSSProperties = {
    background: theme.bg,
    color: theme.color,
    border: `1px solid ${theme.border}`,
    display: "inline-block",
    padding: "0.125rem 0.5rem",
    borderRadius: "var(--radius-pill)",
    fontSize: "0.6875rem",
    fontWeight: 500,
    letterSpacing: "0.01em",
    whiteSpace: "nowrap",
  };

  return <span style={style}>{LABELS[provider] ?? provider}</span>;
}
