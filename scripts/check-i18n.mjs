// F-24 taraması: t("...") anahtarları sözlükte eksik mi? (node scripts/check-i18n.mjs)
import fs from "node:fs";
import path from "node:path";

const root = "apps/web/src";
const dicts = {};
for (const f of fs.readdirSync(path.join(root, "i18n")).filter((f) => f.startsWith("dict-"))) {
  const src = fs.readFileSync(path.join(root, "i18n", f), "utf8");
  let m;
  const re = /^\s*["']((?:[^"'\\]|\\.)*)["']\s*:/gm;
  while ((m = re.exec(src))) dicts[m[1]] = true;
}

const used = {};
const files = [];
(function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p);
    else if (p.endsWith(".tsx") || p.endsWith(".ts")) files.push(p);
  }
})(root);

for (const f of files) {
  if (f.includes("i18n")) continue;
  const src = fs.readFileSync(f, "utf8");
  let m;
  const re = /t\(\s*["']((?:[^"'\\]|\\.)*)["']/g;
  while ((m = re.exec(src))) used[m[1]] = true;
}

const missing = Object.keys(used).filter((k) => !(k in dicts));
console.log(`MISSING ${missing.length} / USED ${Object.keys(used).length}`);
for (const k of missing) console.log(JSON.stringify(k));
