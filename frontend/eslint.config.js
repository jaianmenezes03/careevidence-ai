import js from "@eslint/js";
import prettier from "eslint-config-prettier";
import jsxA11y from "eslint-plugin-jsx-a11y";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist/", "dist-fixture/", "coverage/", "src/api/generated/"] },
  js.configs.recommended,
  {
    files: ["**/*.{ts,tsx}"],
    extends: [tseslint.configs.strictTypeChecked, jsxA11y.flatConfigs.strict],
    plugins: { "react-hooks": reactHooks },
    languageOptions: {
      globals: globals.browser,
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    rules: reactHooks.configs.recommended.rules,
  },
  {
    // Screens reach the network only through src/api.
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/api/**", "src/fixtures/**"],
    rules: { "no-restricted-globals": ["error", "fetch", "EventSource", "XMLHttpRequest"] },
  },
  {
    // src/api/zod.ts configures Zod for the security policy (ADR-040).
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/api/zod.ts"],
    rules: { "no-restricted-imports": ["error", { name: "zod", message: "Use src/api/zod." }] },
  },
  {
    // Text of the API is never read as HTML (ADR-040).
    files: ["src/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-syntax": [
        "error",
        {
          selector:
            "JSXAttribute[name.name='dangerouslySetInnerHTML'], AssignmentExpression > MemberExpression.left[property.name=/^(inner|outer)HTML$/], CallExpression[callee.property.name='insertAdjacentHTML']",
          message: "Show it as text, not as HTML.",
        },
      ],
    },
  },
  { files: ["**/*.{js,mjs}"], languageOptions: { globals: globals.node } },
  prettier,
);
