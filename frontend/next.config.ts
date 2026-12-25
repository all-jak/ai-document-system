import type { NextConfig } from "next";

/** Where the API runs, as seen from this server. The browser only ever talks to this app. */
const api = process.env.API_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactCompiler: true,
  typedRoutes: true,
  devIndicators: false,
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
  experimental: {
    // Pages hold no data of their own, so the browser may keep them for a while. This makes
    // going back and forth between them instant.
    staleTimes: { dynamic: 300 },
  },
  // In production the reverse proxy in front of both sends /api to the API directly.
  rewrites: async () => [{ source: "/api/:path*", destination: `${api}/:path*` }],
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "same-origin" },
        { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      ],
    },
  ],
};

export default config;
