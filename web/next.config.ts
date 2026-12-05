import type { NextConfig } from "next";

const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  ...(process.env.RP_WEB_BUILD_DIR ? { distDir: process.env.RP_WEB_BUILD_DIR } : {}),
};
export default config;
