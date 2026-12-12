import type { NextConfig } from "next";

function resolveApiUrl(): string {
  const raw = process.env.API_URL?.trim();
  if (!raw) {
    throw new Error("API_URL is required so /api can be proxied to FastAPI.");
  }

  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    throw new Error(`API_URL must be a valid absolute URL, received: "${raw}"`);
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error(`API_URL must use http or https, received: "${raw}"`);
  }

  if (raw.endsWith("/") || (parsed.pathname && parsed.pathname !== "/")) {
    throw new Error(
      `API_URL must not include a trailing slash or path, received: "${raw}"`,
    );
  }

  return raw;
}

const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    const apiUrl = resolveApiUrl();
    return [
      {
        source: "/api/:path*",
        destination: `${apiUrl}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
