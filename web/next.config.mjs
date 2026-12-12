import { copyFileSync, mkdirSync, existsSync } from "node:fs";
mkdirSync("public/vendor", { recursive: true });
for (const file of ["molstar.js", "molstar.css"])
  if (
    !existsSync("public/vendor/" + file) ||
    process.env.NODE_ENV !== "production"
  )
    copyFileSync(
      "node_modules/molstar/build/viewer/" + file,
      "public/vendor/" + file,
    );
export default {
  devIndicators: false,
  outputFileTracingRoot: process.cwd(),
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination:
          (process.env.API_ORIGIN || "http://127.0.0.1:8765") + "/api/:path*",
      },
    ];
  },
};
