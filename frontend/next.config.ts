import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  // The app is opened on 127.0.0.1, which Next treats as a different origin from localhost.
  allowedDevOrigins: ["127.0.0.1"],
};

export default nextConfig;
