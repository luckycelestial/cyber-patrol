import type { Config } from "tailwindcss";

const config: Config = {
<<<<<<< HEAD
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {},
=======
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        navy: {
          DEFAULT: "#142B49",
          dark: "#10233C",
          hover: "#1E3A5F",
          light: "#234675",
        },
        brand: {
          DEFAULT: "#2563EB",
          hover: "#1D4ED8",
          subtle: "#EFF6FF",
        },
        canvas: "#F4F6FA",
        surface: "#FFFFFF",
        ink: {
          DEFAULT: "#172B4D",
          secondary: "#64748B",
          muted: "#94A3B8",
        },
        hairline: "#E2E8F0",
        status: {
          success: "#15803D",
          "success-bg": "#F0FDF4",
          "success-border": "#BBF7D0",
          warning: "#D97706",
          "warning-bg": "#FFFBEB",
          "warning-border": "#FDE68A",
          critical: "#DC2626",
          "critical-bg": "#FEF2F2",
          "critical-border": "#FECACA",
          info: "#2563EB",
          "info-bg": "#EFF6FF",
          "info-border": "#BFDBFE",
        },
      },
      fontFamily: {
        sans: ["var(--font-inter)", "Inter", "system-ui", "-apple-system", "sans-serif"],
      },
      borderRadius: {
        card: "14px",
        panel: "12px",
      },
      boxShadow: {
        card: "0 1px 3px 0 rgba(20, 43, 73, 0.05), 0 1px 2px -1px rgba(20, 43, 73, 0.03)",
        elevated: "0 8px 24px -4px rgba(20, 43, 73, 0.10), 0 2px 6px -2px rgba(20, 43, 73, 0.05)",
      },
    },
>>>>>>> origin/ui-updates
  },
  plugins: [],
};

export default config;
