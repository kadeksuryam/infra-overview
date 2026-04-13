import type { Config } from "tailwindcss";
import animate from "tailwindcss-animate";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        // Legacy theme tokens
        bg: "var(--bg)",
        surface: "var(--surface)",
        "surface-hover": "var(--surface-hover)",
        border: "var(--border)",
        text: "var(--text)",
        "text-secondary": "var(--text-secondary)",
        muted: "var(--text-muted)",
        accent: "var(--accent)",
        green: "var(--green)",
        red: "var(--red)",
        yellow: "var(--yellow)",
        purple: "var(--purple)",
        // shadcn/ui semantic tokens mapped to our theme
        background: "var(--bg)",
        foreground: "var(--text)",
        card: { DEFAULT: "var(--surface)", foreground: "var(--text)" },
        primary: { DEFAULT: "var(--accent)", foreground: "#ffffff" },
        secondary: { DEFAULT: "var(--surface-hover)", foreground: "var(--text)" },
        destructive: { DEFAULT: "var(--red)", foreground: "#ffffff" },
        "muted-foreground": "var(--text-muted)",
        input: "var(--border)",
        ring: "var(--accent)",
      },
      borderRadius: {
        DEFAULT: "var(--radius)",
        lg: "var(--radius-lg)",
        pill: "var(--radius-pill)",
      },
      fontFamily: {
        sans: [
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Helvetica",
          "Arial",
          "sans-serif",
        ],
        mono: [
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Monaco",
          "Consolas",
          "monospace",
        ],
      },
      fontSize: {
        "2xs": "0.6875rem",
        ui: "0.8125rem",
        xs: "0.75rem",
      },
    },
  },
  plugins: [animate],
} satisfies Config;
