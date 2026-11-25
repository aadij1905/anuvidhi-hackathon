import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: { brand: { dark: "#2c4727", DEFAULT: "#385723", light: "#e8f3e1", accent: "#d47419" } },
    },
  },
} satisfies Config;
