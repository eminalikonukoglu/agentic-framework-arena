#!/usr/bin/env node
// check-modal-guards.mjs — Faz 0.3 regresyon kilidi (F-01)
//
// apps/web/src altındaki tüm .tsx dosyalarında koşulsuz <Modal kullanımını yakalar.
// Kural: her <Modal kullanımı bir && veya ? : guard'ı içinde olmalıdır — guard izi
// kullanım satırının kendisinde ya da hemen üstündeki 2 satırda aranır.
// Modal bileşeni koşulsuz mount edildiğinde sayfa açılır açılmaz kapanamayan bir
// modal çıkıyor (F-01); bu betik o kalıbın geri dönmesini engeller.
//
// İstisnalar:
//  - src/components/UI.tsx: Modal bileşeninin tanımı buradadır.
//  - Yorum satırları/blokları taranmaz.
//  - Kullanımın üstündeki 3 satırlık pencerede `modal-guard: allow` yorumu varsa
//    o kullanım elle onaylı sayılır (allowlist).
//
// Bağımlılık yok: node scripts/check-modal-guards.mjs

import { readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const repoRoot = fileURLToPath(new URL("..", import.meta.url));
const srcDir = join(repoRoot, "apps", "web", "src");

function listTsxFiles(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...listTsxFiles(full));
    else if (entry.isFile() && entry.name.endsWith(".tsx")) out.push(full);
  }
  return out;
}

// Kullanım satırı: <Modal boşlukla/etiket kapanışıyla devam etmeli (import veya // <Modal yazısı değil).
const MODAL_USAGE = /<Modal(?=[\s/>.])/;

const violations = [];
for (const file of listTsxFiles(srcDir).sort()) {
  const rel = relative(repoRoot, file).split(sep).join("/");
  if (rel === "apps/web/src/components/UI.tsx") continue; // bileşen tanımı
  const lines = readFileSync(file, "utf8").split(/\r?\n/);
  lines.forEach((line, index) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    if (trimmed.startsWith("//") || trimmed.startsWith("*") || trimmed.startsWith("/*")) return; // yorum
    if (/^import\b/.test(trimmed)) return; // içe aktarma satırları kullanım değildir
    if (!MODAL_USAGE.test(line)) return;
    // Guard izi: kullanım satırı + üstündeki 2 satır
    const window = [lines[index - 2], lines[index - 1], line].filter((l) => l !== undefined).join("\n");
    if (/modal-guard:\s*allow/i.test(window)) return; // elle onaylı allowlist
    if (window.includes("&&")) return; // {kosul && (<Modal …>)}
    if (/\?[^?\r\n]*:/.test(window)) return; // {kosul ? (<Modal …>) : (…)}
    violations.push(`${rel}:${index + 1}`);
  });
}

if (violations.length > 0) {
  console.error(`check:modal-guards — ${violations.length} koşulsuz <Modal kullanımı bulundu:`);
  for (const violation of violations) console.error(`  - ${violation}`);
  console.error("Her <Modal kullanımı bir `&&` veya `? :` guard'ı içinde olmalı (F-01).");
  console.error("Bilinçli istisna için kullanımın üstüne `// modal-guard: allow` yorumunu ekleyin.");
  process.exit(1);
}

console.log("check:modal-guards — 0 ihlal.");
