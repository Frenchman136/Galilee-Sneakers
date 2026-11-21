/** Design tokens from section 9 of the pseudocode: one accent colour, soft neutrals, one easing curve. */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./dashboard/templates/**/*.html",
    "./static/js/**/*.js",
    "./core/templatetags/*.py",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#fbfbfd",
        surface: "#f5f5f7",
        ink: "#1d1d1f",
        muted: "#6e6e73",
        line: "#d2d2d7",
        accent: { DEFAULT: "#0071e3", hover: "#0077ed" },
        good: "#1f9d4c",
        warn: "#b25e00",
        bad: "#d70015",
      },
      fontFamily: {
        sans: [
          "-apple-system",
          "BlinkMacSystemFont",
          '"SF Pro Display"',
          '"SF Pro Text"',
          "Inter",
          '"Segoe UI"',
          "Roboto",
          "sans-serif",
        ],
      },
      borderRadius: { card: "24px" },
      boxShadow: {
        soft: "0 4px 24px rgba(0,0,0,0.06)",
        lift: "0 14px 40px rgba(0,0,0,0.12)",
      },
      transitionTimingFunction: { apple: "cubic-bezier(0.28, 0.11, 0.32, 1)" },
      letterSpacing: { tightest: "-0.03em" },
    },
  },
  plugins: [],
};
