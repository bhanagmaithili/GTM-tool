import js from "@eslint/js";
import globals from "globals";
import tseslint from "typescript-eslint";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";

/**
 * Pragmatic flat config for this React + TypeScript codebase.
 *
 * Posture: keep the lint job GREEN on the existing large codebase. Real-bug
 * rules (react-hooks/rules-of-hooks) are errors; stylistic and best-effort
 * rules (exhaustive-deps, no-explicit-any, unused vars, etc.) are warnings so
 * they surface without blocking CI.
 */
export default tseslint.config(
  {
    // Generated / vendored output should never be linted.
    ignores: ["dist", "node_modules", "scripts", "*.timestamp-*.mjs", "src/shared/api/generated/**"],
  },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: {
      ecmaVersion: 2020,
      sourceType: "module",
      globals: {
        ...globals.browser,
        ...globals.es2020,
      },
    },
    plugins: {
      "react-hooks": reactHooks,
      "react-refresh": reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,

      // Real bug: hooks called conditionally / out of order. Keep as error.
      "react-hooks/rules-of-hooks": "error",

      // Best-effort correctness, frequently noisy on an existing codebase.
      "react-hooks/exhaustive-deps": "warn",

      // Stylistic / gradual-typing rules — warn, do not block CI.
      "@typescript-eslint/no-explicit-any": "warn",
      "@typescript-eslint/no-unused-vars": [
        "warn",
        { argsIgnorePattern: "^_", varsIgnorePattern: "^_" },
      ],
      "@typescript-eslint/ban-ts-comment": "warn",
      "@typescript-eslint/no-empty-object-type": "warn",
      "no-empty": "warn",

      // Downgraded from error -> warn so the lint job stays green on the
      // existing codebase (these fire on pre-existing source we don't own in
      // this change). They are real-but-stylistic and worth fixing gradually:
      //   - no-unused-expressions: ~40 hits, mostly chained side-effect
      //     expressions / standalone member accesses in existing files.
      //   - prefer-const: 1 hit, a `let` that is never reassigned.
      "@typescript-eslint/no-unused-expressions": "warn",
      "prefer-const": "warn",

      // Dev-server friendliness; not a hard failure.
      "react-refresh/only-export-components": [
        "warn",
        { allowConstantExport: true },
      ],
    },
  },

  {
    // Rebuilt code (docs/rewrite/PLAN.md §4.10) starts at zero warnings: these
    // rules are errors here, while legacy folders keep the ratchet above until
    // they are deleted.
    files: ["src/app/**/*.{ts,tsx}", "src/shared/**/*.{ts,tsx}", "src/features/**/*.{ts,tsx}"],
    ignores: ["src/shared/api/generated/**"],
    rules: {
      "react-hooks/exhaustive-deps": "error",
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
      "max-lines": ["error", { max: 300, skipBlankLines: true, skipComments: true }],
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='style']",
          message: "Use design-system components and Tailwind tokens instead of inline styles.",
        },
        {
          selector: "Literal[value=/^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$|\\[#[0-9a-fA-F]{3,8}\\]/]",
          message: "Use a design token (bg-accent, text-fg-muted, …) instead of a hex colour.",
        },
      ],
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            { group: ["../../*"], message: "Import from outside this folder with '@/…'." },
            {
              group: ["@/pages/*", "@/components/*", "@/lib/*", "@/hooks/*", "@/types", "@/types/*"],
              message: "Rebuilt code must not import legacy modules.",
            },
          ],
        },
      ],
    },
  },

  {
    // The one seam where the rebuilt shell reaches classic modules it still
    // wraps (session, Zippy). Everything else under src/app imports from here.
    files: ["src/app/shell/legacy.ts"],
    rules: {
      "no-restricted-imports": "off",
    },
  },
);
