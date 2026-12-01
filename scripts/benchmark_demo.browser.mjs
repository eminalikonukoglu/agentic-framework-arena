import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { once } from "node:events";
import { resolve } from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.AFA_PLAYWRIGHT_MODULE ?? "playwright");
const directory = resolve("apps/web/public/benchmark-demo");
const types = {
  "index.html": "text/html",
  "demo.css": "text/css",
  "demo.mjs": "text/javascript",
  "runs.json": "application/json",
  "report.html": "text/html",
  "report.md": "text/markdown",
};
const server = createServer(async (request, response) => {
  const file = request.url === "/" ? "index.html" : request.url.slice(1);
  if (!Object.hasOwn(types, file)) {
    response.writeHead(404).end();
    return;
  }
  try {
    const body = await readFile(resolve(directory, file));
    response.writeHead(200, { "Content-Type": types[file] }).end(body);
  } catch {
    response.writeHead(404).end();
  }
});
server.listen(0, "127.0.0.1");
await once(server, "listening");
let browser;
try {
  browser = await chromium.launch({ executablePath: process.env.AFA_CHROMIUM_EXECUTABLE });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error));
  const origin = `http://127.0.0.1:${server.address().port}`;
  await page.goto(origin);
  await page.locator("#workbench").waitFor();
  assert.match(await page.locator("#provenance").textContent(), /Scripted mock model/);
  assert.match(await page.locator("#ranking").textContent(), /tied/);
  await page.selectOption("#task", "order-lookup");
  await page.selectOption("#framework", "google-adk");
  const rows = page.locator("#runs details");
  assert.equal(await rows.count(), 3);
  await rows.first().locator("summary").click();
  assert.match(await rows.first().textContent(), /tool.completed lookup_order/);
  const weight = page.locator("#weight");
  await weight.press("End");
  for (let count = 0; count < 6; count += 1) await weight.press("ArrowLeft");
  assert.equal(await page.locator("#weightValue").textContent(), "70%");
  assert.equal(await page.locator("#cards article").count(), 2);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.ok((await page.request.get(`${origin}/report.html`)).ok());
  assert.ok((await page.request.get(`${origin}/report.md`)).ok());
  assert.deepEqual(errors, []);
  console.log("Benchmark demo filters, weighting, tool trace, downloads, and mobile layout passed.");
} finally {
  await browser?.close();
  server.close();
}
