import { describe, expect, it } from "vitest";

import { formatBytes, formatCost, formatUptime, freshnessLabel } from "./format";

describe("formatCost", () => {
  it("formats EUR by default", () => {
    expect(formatCost(42)).toBe("€42/mo");
  });
  it("returns em dash for null", () => {
    expect(formatCost(null)).toBe("—");
  });
  it("supports USD/GBP", () => {
    expect(formatCost(10, "USD")).toBe("$10/mo");
    expect(formatCost(10, "GBP")).toBe("£10/mo");
  });
  it("precise mode keeps two decimals", () => {
    expect(formatCost(19.99, "EUR", true)).toBe("€19.99/mo");
  });
});

describe("formatBytes", () => {
  it("handles common sizes", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1024)).toBe("1.0 KB");
    expect(formatBytes(1024 * 1024 * 1024)).toBe("1.0 GB");
  });
});

describe("formatUptime", () => {
  it("formats days+hours when > 1 day", () => {
    expect(formatUptime(86400 * 2 + 3600 * 5)).toBe("2d 5h");
  });
  it("falls back to hours/minutes", () => {
    expect(formatUptime(3600 + 60 * 30)).toBe("1h 30m");
  });
});

describe("freshnessLabel", () => {
  it("handles null", () => {
    expect(freshnessLabel(null)).toBe("never");
  });
  it("returns a relative string for recent times", () => {
    const recent = new Date(Date.now() - 5 * 60 * 1000).toISOString();
    expect(freshnessLabel(recent)).toBe("5m ago");
  });
});
