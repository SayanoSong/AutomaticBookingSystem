import { parse } from 'yaml'

const BACKEND = process.env.BACKEND_URL || 'http://127.0.0.1:8000'
const proxyTimeout = Number(process.env.BACKEND_PROXY_TIMEOUT_MS ?? 180000)
if (!Number.isSafeInteger(proxyTimeout) || proxyTimeout <= 0) {
  throw new Error('BACKEND_PROXY_TIMEOUT_MS must be a positive integer')
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  experimental: { proxyTimeout },
  webpack(config) {
    config.module.rules.push({ test: /\.ya?ml$/, type: 'json', parser: { parse } })
    return config
  },
  // Proxy /api/* to the FastAPI backend so the browser stays same-origin (no CORS).
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${BACKEND}/api/:path*` }]
  },
}

export default nextConfig
