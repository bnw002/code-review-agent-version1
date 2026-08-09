/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// Proxies /api and /ws to the backend (SPEC §26.3) so the dev server
// never needs CORS configuration. The target is env-driven rather than
// a hardcoded `localhost:8000`: that host is correct when running `npm
// run dev` directly (SPEC's own recommended workflow), but wrong inside
// the docker-compose `frontend` service's own container, where the API
// is reachable only via the Compose service name `api` — the exact same
// "localhost is a host-side-only address" mistake docker-compose.yml's
// `api`/`worker` services already hit once in Epic P3 for their own
// Postgres/Redis DSNs, fixed there the same way: an environment
// override, not a change to the shared default.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const apiTarget = env.VITE_API_PROXY_TARGET || "http://localhost:8000";
  const wsTarget = env.VITE_WS_PROXY_TARGET || "ws://localhost:8000";

  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        "/api": apiTarget,
        "/ws": { target: wsTarget, ws: true },
      },
    },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/vitest.setup.ts"],
      css: false,
      // Scoped to component tests only — `e2e/` is Playwright's own
      // suite (`npm run test:e2e`) and uses a `test()` global that
      // isn't compatible with Vitest's runner; Vitest's own default
      // include glob is broad enough to otherwise pick it up too.
      include: ["src/**/*.test.{ts,tsx}"],
    },
  };
});