/** Formatting helpers for cost, bytes, durations, and percentages. */

export function formatCost(
  amount: number | null | undefined,
  currency = "EUR",
  precise = false,
): string {
  if (amount == null) return "—";
  const symbol = currency === "USD" ? "$" : currency === "GBP" ? "£" : "€";
  const value = precise ? amount.toFixed(2) : Math.round(amount).toString();
  return `${symbol}${value}/mo`;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null) return "—";
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB", "PB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  const value = bytes / Math.pow(1024, i);
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[i]}`;
}

export function formatUptime(seconds: number | null | undefined): string {
  if (seconds == null) return "—";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${minutes}m`;
  return `${minutes}m`;
}

export function freshnessLabel(timestamp: string | null | undefined): string {
  if (!timestamp) return "never";
  const t = new Date(timestamp).getTime();
  const ageS = Math.floor((Date.now() - t) / 1000);
  if (ageS < 60) return `${ageS}s ago`;
  if (ageS < 3600) return `${Math.floor(ageS / 60)}m ago`;
  if (ageS < 86400) return `${Math.floor(ageS / 3600)}h ago`;
  return `${Math.floor(ageS / 86400)}d ago`;
}
