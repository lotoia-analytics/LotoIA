import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        azul: { DEFAULT: "#2337f5", escuro: "#1526c4" },
        noite: "#050a30",
        violeta: "#a78bfa",
        nevoa: "#edeaff",
        texto: "#434a75",
      },
      fontFamily: {
        sans: ["var(--font-text)", "system-ui", "sans-serif"],
        display: ["var(--font-display)", "system-ui", "sans-serif"],
        logo: ["var(--font-inter)", "system-ui", "sans-serif"],
      },
      keyframes: {
        marcar: { from: { backgroundColor: "transparent", color: "#fff" } },
      },
      animation: {
        marcar: "marcar 0.25s ease-out backwards",
      },
    },
  },
  plugins: [],
};

export default config;
