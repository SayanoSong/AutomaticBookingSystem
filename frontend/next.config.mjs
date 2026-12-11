/** @type {import('next').NextConfig} */
const BACKEND = process.env.BACKEND_URL || 'http://127.0.0.1:8000'

const nextConfig = {
  reactStrictMode: true,
  // Proxy /api/* to the FastAPI backend so the browser stays same-origin (no CORS).
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${BACKEND}/api/:path*` }]
  },
}

export default nextConfig