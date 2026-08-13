/** @type {import('next').NextConfig} */
const nextConfig = {
  // The backend is a separate long-running service (Railway/Render/Fly.io).
  // The browser calls it directly via NEXT_PUBLIC_API_URL — no rewrites,
  // no same-origin assumption.
};

module.exports = nextConfig;
