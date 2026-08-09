import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";

// RTL's auto-cleanup-after-each-test only self-registers when it detects
// a *global* `afterEach` — deliberately not enabled here (vite.config.ts
// doesn't set `test.globals: true`, to keep tsconfig.app.json's `types:
// []` meaningful for production code, per the Iteration 2 finding), so
// it's wired up explicitly instead. Without this, every test in a file
// keeps rendering into the same jsdom document without unmounting the
// previous render, corrupting later queries in the same file (surfaced
// by Dashboard.test.tsx: "Select a repository" resolving to N elements).
afterEach(cleanup);