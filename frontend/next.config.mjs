/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  webpack: (config, { dev }) => {
    if (dev) {
      // Avoid stale/corrupted .next webpack pack files when synced under OneDrive on Windows
      config.cache = false;
    }
    return config;
  },
};

export default nextConfig;

