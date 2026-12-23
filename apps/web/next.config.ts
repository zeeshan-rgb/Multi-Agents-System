import type { NextConfig } from "next";

const config: NextConfig = {
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        {
          key: "Content-Security-Policy",
          value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'",
        },
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "X-Content-Type-Options", value: "nosniff" },
      ],
    },
  ],
  poweredByHeader: false,
  // The default gives up after 30 seconds, while an AI call with its retries can take minutes and still be charged.
  experimental: { proxyTimeout: 600_000 },
};

export default config;
