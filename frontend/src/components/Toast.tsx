/**
 * Tiny global toast system. Mirrors the legacy `showToast` event used by
 * the HTMX UI: any component can call `pushToast({type, message})` and a
 * top-right banner appears for ~3.5s, then auto-dismisses.
 *
 * Used by mutation hooks (success/error) and the auth flow.
 */
import clsx from "clsx";
import {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

export type ToastKind = "success" | "error" | "info" | "warning";

interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
}

interface ToastContextShape {
  push(kind: ToastKind, message: string): void;
  success(message: string): void;
  error(message: string): void;
}

const ToastContext = createContext<ToastContextShape | null>(null);

let _nextId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const push = useCallback((kind: ToastKind, message: string) => {
    const id = _nextId++;
    setToasts((cur) => [...cur, { id, kind, message }]);
  }, []);

  const ctx: ToastContextShape = {
    push,
    success: (m) => push("success", m),
    error: (m) => push("error", m),
  };

  return (
    <ToastContext.Provider value={ctx}>
      {children}
      <div className="fixed top-4 right-4 z-[1000] flex flex-col gap-2 pointer-events-none">
        {toasts.map((t) => (
          <ToastItem
            key={t.id}
            toast={t}
            onClose={() => setToasts((cur) => cur.filter((x) => x.id !== t.id))}
          />
        ))}
      </div>
    </ToastContext.Provider>
  );
}

function ToastItem({ toast, onClose }: { toast: Toast; onClose: () => void }) {
  useEffect(() => {
    const t = setTimeout(onClose, 3500);
    return () => clearTimeout(t);
  }, [onClose]);

  return (
    <div
      role="status"
      className={clsx(
        "pointer-events-auto rounded-lg border px-4 py-3 text-sm shadow-lg max-w-sm",
        toast.kind === "success" &&
          "border-green bg-green/10 text-green",
        toast.kind === "error" && "border-red bg-red/10 text-red",
        toast.kind === "warning" &&
          "border-yellow bg-yellow/10 text-yellow",
        toast.kind === "info" && "border-border bg-surface text-text",
      )}
    >
      {toast.message}
    </div>
  );
}

export function useToast(): ToastContextShape {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    // Headless fallback so unit tests don't need the provider.
    return {
      push: () => {},
      success: () => {},
      error: () => {},
    };
  }
  return ctx;
}
