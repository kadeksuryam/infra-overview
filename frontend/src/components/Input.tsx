/**
 * Form input matching the legacy .form-group input styles:
 *   width: 100%; padding: 0.5rem 0.625rem; border: 1px solid var(--border);
 *   border-radius: var(--radius); background: var(--bg); color: var(--text);
 *   font-size: 0.8125rem; focus: border-color var(--accent).
 */
import clsx from "clsx";
import { InputHTMLAttributes, forwardRef } from "react";

const inputClass =
  "w-full rounded border border-border bg-bg px-2.5 py-2 text-ui text-text " +
  "focus:outline-none focus:border-accent transition-colors duration-150 " +
  "placeholder:text-muted/60";

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  mono?: boolean;
  /** Convenience: called with the string value (instead of the full event). */
  onValueChange?: (value: string) => void;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, mono, className, onValueChange, onChange, ...props }, ref) => {
    const handleChange = onValueChange
      ? (e: React.ChangeEvent<HTMLInputElement>) => {
          onValueChange(e.target.value);
          onChange?.(e);
        }
      : onChange;

    const input = (
      <input
        ref={ref}
        className={clsx(inputClass, mono && "font-mono", className)}
        onChange={handleChange}
        {...props}
      />
    );

    if (!label) return input;

    return (
      <label className="block text-ui">
        <span className="text-2xs uppercase text-muted tracking-wider">
          {label}
        </span>
        <div className="mt-0.5">{input}</div>
      </label>
    );
  },
);
Input.displayName = "Input";

/** Select with the same styling as Input. */
export function Select({
  label,
  className,
  children,
  onValueChange,
  onChange,
  ...props
}: {
  label?: string;
  onValueChange?: (value: string) => void;
} & React.SelectHTMLAttributes<HTMLSelectElement>) {
  const handleChange = onValueChange
    ? (e: React.ChangeEvent<HTMLSelectElement>) => {
        onValueChange(e.target.value);
        onChange?.(e);
      }
    : onChange;

  const select = (
    <select className={clsx(inputClass, className)} onChange={handleChange} {...props}>
      {children}
    </select>
  );

  if (!label) return select;

  return (
    <label className="block text-ui">
      <span className="text-2xs uppercase text-muted tracking-wider">
        {label}
      </span>
      <div className="mt-0.5">{select}</div>
    </label>
  );
}
