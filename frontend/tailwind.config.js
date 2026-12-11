/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: "rgb(var(--bg) / <alpha-value>)", surface: "rgb(var(--surface) / <alpha-value>)", subtle: "rgb(var(--subtle) / <alpha-value>)", sidebar: "rgb(var(--sidebar) / <alpha-value>)",
        ink: "rgb(var(--ink) / <alpha-value>)", muted: "rgb(var(--muted) / <alpha-value>)", faint: "rgb(var(--faint) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)", accent: "rgb(var(--accent) / <alpha-value>)", "accent-fill": "rgb(var(--accent-fill) / <alpha-value>)", "accent-ink": "rgb(var(--accent-ink) / <alpha-value>)",
        good: "rgb(var(--good) / <alpha-value>)", warn: "rgb(var(--warn) / <alpha-value>)", bad: "rgb(var(--bad) / <alpha-value>)",
      },
      fontFamily: { sans: ['-apple-system', 'BlinkMacSystemFont', '"SF Pro Text"', 'Inter', '"Segoe UI Variable"', '"Segoe UI"', 'Roboto', 'sans-serif'], mono: ['"SF Mono"', 'ui-monospace', 'Menlo', 'Consolas', 'monospace'] },
      borderRadius: { xl: "14px", lg: "10px", md: "8px" },
      boxShadow: { card: "0 1px 2px rgb(0 0 0 / .04), 0 2px 12px rgb(0 0 0 / .04)", pop: "0 8px 40px rgb(0 0 0 / .16), 0 0 0 1px rgb(0 0 0 / .05)" },
    },
  },
  plugins: [],
};
