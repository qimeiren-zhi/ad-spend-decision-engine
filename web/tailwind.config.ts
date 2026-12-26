import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#F5F5F7",
        card: "#FFFFFF",
        "card-dark": "#0B0B0D",
        "surface-alt": "#EFEFF2",
        ink: "#000000",
        "ink-sub": "#3A3A3C",
        muted: "#6E6E73",
        "micro-label": "#71717A",
        hairline: "#EAE9EC",
        "line-soft": "#E5E5EA",
        hero: "#C2FF47",
        "hero-dark-text": "#3F6212",
        "hero-soft": "#F4FCE6",
        "caution-bg": "#FFFBEB",
        "caution-border": "#F59E0B",
        "caution-ink": "#92400E",
        "alert-bg": "#FEF2F2",
        "alert-border": "#EF4444",
        "alert-ink": "#991B1B",
        "ok-bg": "#F2FCE2",
        "ok-border": "#BEF264",
        "ok-ink": "#365314",
      },
      fontFamily: {
        sans: [
          "Urbanist",
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "PingFang SC",
          "Microsoft YaHei",
          "sans-serif",
        ],
        mono: [
          "JetBrains Mono",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "monospace",
        ],
      },
      borderRadius: {
        card: "24px",
      },
      boxShadow: {
        ledgerix: "0 4px 20px rgba(0, 0, 0, 0.03)",
        tooltip: "0 10px 28px rgba(0, 0, 0, 0.10)",
      },
    },
  },
  plugins: [],
};

export default config;
