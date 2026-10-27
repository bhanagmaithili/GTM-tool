import { defineConfig } from "orval";

// Generates typed TanStack Query hooks for /api/v2 from the backend's OpenAPI
// contract. Regenerate with `npm run api:generate` after
// `python -m gtm.tools.export_openapi > frontend/src/shared/api/openapi.json`.
// Never edit the generated files by hand; CI fails if they drift.
export default defineConfig({
  gtm: {
    input: { target: "./src/shared/api/openapi.json" },
    output: {
      mode: "tags-split",
      target: "./src/shared/api/generated",
      schemas: "./src/shared/api/generated/model",
      client: "react-query",
      httpClient: "fetch",
      clean: true,
      override: {
        mutator: { path: "./src/shared/api/http.ts", name: "apiFetch" },
        fetch: { includeHttpResponseReturnType: false },
        query: { signal: true },
      },
    },
  },
});
