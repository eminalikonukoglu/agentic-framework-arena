// [10-09] `pnpm lint` kırıktı: eslint 9 flat-config bekliyor, dosya yoktu.
// Kapsam bilinçli olarak JS/MJS ile sınırlı — TS/TSX type-safety zaten
// `tsc -b` (pnpm typecheck) ile zorlanıyor; burada ikinci bir TS parser
// zinciri (typescript-eslint) kurmadan lint çalışır hâle getirilir.
import js from "@eslint/js";
import globals from "globals";

export default [
  {
    ignores: [
      "**/node_modules/**",
      "**/dist/**",
      "**/coverage/**",
      "**/.venv/**",
      "dependencies/**",
      "frontend/**",
      // [10-09] docs/plans altındaki vendored skill asset'leri (taste-skill GLSL/demo
      // kodu) arena çalışma zamanının parçası değil — plan dokümanı eklentisidir.
      "docs/plans/**",
    ],
  },
  js.configs.recommended,
  {
    files: ["**/*.js", "**/*.mjs", "**/*.cjs"],
    languageOptions: {
      ecmaVersion: 2024,
      sourceType: "module",
      // Script'ler hem tarayıcı hem node bağlamında çalışır (fetch/console vs process).
      globals: { ...globals.browser, ...globals.node },
    },
    rules: {
      "no-unused-vars": ["warn", { argsIgnorePattern: "^_" }],
    },
  },
];
