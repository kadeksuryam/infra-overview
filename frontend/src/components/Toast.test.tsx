import { act, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ToastProvider, useToast } from "./Toast";

function Trigger({ kind, message }: { kind: "success" | "error"; message: string }) {
  const toast = useToast();
  return (
    <button onClick={() => toast[kind](message)}>fire</button>
  );
}

describe("ToastProvider", () => {
  it("renders a toast on push", () => {
    render(
      <ToastProvider>
        <Trigger kind="success" message="hello" />
      </ToastProvider>,
    );
    act(() => {
      screen.getByText("fire").click();
    });
    expect(screen.getByText("hello")).toBeInTheDocument();
  });

  it("auto-dismisses after the timeout", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger kind="error" message="bye" />
      </ToastProvider>,
    );
    act(() => {
      screen.getByText("fire").click();
    });
    expect(screen.queryByText("bye")).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(screen.queryByText("bye")).not.toBeInTheDocument();
    vi.useRealTimers();
  });

  it("useToast outside the provider is a no-op (headless fallback)", () => {
    // No provider → push/success/error are no-ops, doesn't crash
    render(<Trigger kind="success" message="x" />);
    act(() => {
      screen.getByText("fire").click();
    });
    // No toast rendered
    expect(screen.queryByText("x")).not.toBeInTheDocument();
  });
});
