import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "node_modules", "src/api/types.ts"] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  // Browser code: no Node globals (`process`, `Buffer`, ...).
  {
    files: ["src/**/*.{ts,tsx}"],
    languageOptions: { globals: { ...globals.browser } },
  },
  // React hooks rules (rules-of-hooks, exhaustive-deps, ...) on components.
  {
    files: ["src/**/*.tsx"],
    ...reactHooks.configs.flat.recommended,
  },
  // Node globals only for scripts and config files.
  {
    files: ["scripts/**", "*.config.{js,ts,mjs}"],
    languageOptions: { globals: { ...globals.node } },
  },
);
