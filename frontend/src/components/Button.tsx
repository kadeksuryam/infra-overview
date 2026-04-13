/**
 * Button component matching the legacy .btn styles exactly.
 *
 * Legacy CSS:
 *   .btn { background: var(--surface); border: 1px solid var(--border);
 *          border-radius: var(--radius); padding: 0.375rem 0.875rem;
 *          font-size: 0.8125rem; font-weight: 500; min-height: 32px;
 *          transition: all 0.15s; }
 *   .btn:hover { border-color: var(--accent); }
 *   .btn-primary { background: var(--accent); color: #fff; border-color: var(--accent); }
 *   .btn-primary:hover { opacity: 0.9; }
 *   .btn-danger { color: var(--red); border-color: transparent; }
 *   .btn-danger:hover { border-color: var(--red); }
 *   .btn-ghost { background: transparent; border-color: transparent; }
 *   .btn-ghost:hover { background: var(--surface-hover); }
 */
import clsx from "clsx";
import { ButtonHTMLAttributes, forwardRef } from "react";

type Variant = "default" | "primary" | "danger" | "ghost";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
}

const base =
  "inline-flex items-center gap-1.5 rounded px-3.5 py-1.5 text-[0.8125rem] font-medium cursor-pointer min-h-8 transition-all duration-150 disabled:opacity-50 disabled:cursor-not-allowed";

const variants: Record<Variant, string> = {
  default:
    "bg-surface border border-border text-text hover:border-accent hover:no-underline",
  primary:
    "bg-accent border border-accent text-white hover:opacity-90 hover:no-underline",
  danger:
    "bg-transparent border border-transparent text-red hover:border-red hover:no-underline",
  ghost:
    "bg-transparent border border-transparent text-text hover:bg-surface-hover hover:no-underline",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ variant = "default", className, ...props }, ref) => (
    <button
      ref={ref}
      className={clsx(base, variants[variant], className)}
      {...props}
    />
  ),
);
Button.displayName = "Button";
