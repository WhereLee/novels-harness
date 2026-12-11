import { chromium } from "playwright";

const [, , base, path, channel] = process.argv;
if (!base || !path) {
  console.error("usage: node perf-first-frame.mjs <base> <path> [channel]");
  process.exit(2);
}
const browser = await chromium.launch({
  channel: channel || "chrome",
  headless: true,
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    locale: "zh-CN",
  });
  const started = Date.now();
  await page.goto(base + path, { waitUntil: "domcontentloaded" });
  await page
    .getByRole("textbox", { name: "输入问题" })
    .waitFor({ state: "visible", timeout: 15000 });
  console.log(JSON.stringify({ ms: Date.now() - started }));
} finally {
  await browser.close();
}
