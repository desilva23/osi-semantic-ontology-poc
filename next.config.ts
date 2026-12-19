import type { NextConfig } from "next";

// In production on Vercel, /api/* is served by the Python function in api/index.py
// (see vercel.json). In local development, forward it to uvicorn on port 8000.
const devApi = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  devIndicators: false,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  rewrites() {
    if (process.env.NODE_ENV !== "development") return [];
    return [{ source: "/api/:path*", destination: `${devApi}/api/:path*` }];
  },
};

export default nextConfig;
