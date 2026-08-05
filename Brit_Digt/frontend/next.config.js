/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  output: 'standalone',
  images: {
    remotePatterns: [
      { protocol: 'http',  hostname: 'localhost', port: '5000' },
      { protocol: 'https', hostname: '*.neon.tech' },
    ],
    domains: ['localhost'],
  },
  async rewrites() {
    const backendUrl = process.env.NEXT_PUBLIC_API_URL ?? 'https://brit-digi-1britannia-digi-print-backend.onrender.com';
    return [
      {
        source: '/api/:path*',
        destination: `${backendUrl}/api/:path*`,
      },
    ];
  },
  webpack(config) {
    // Fabric.js needs canvas; Three.js needs canvas + webgl — both must be
    // excluded from the server bundle since they require a real DOM / GPU.
    config.externals = config.externals || [];
    if (Array.isArray(config.externals)) {
      config.externals.push({ canvas: 'canvas' });
    }
    return config;
  },
};

module.exports = nextConfig;
