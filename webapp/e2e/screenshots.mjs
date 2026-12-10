// Mini App screenshots for docs/screenshots: 360/390/430 px × light/dark.
// Needs the demo API (backend/scripts/demo_api.py) and `vite preview` proxying to it.
//   node e2e/screenshots.mjs <init-data-file> [baseUrl] [outDir]
import fs from "node:fs";
import path from "node:path";

import { chromium } from "playwright";

const [initFile, base = "http://127.0.0.1:4173", out = "../docs/screenshots"] = process.argv.slice(2);
const initData = fs.readFileSync(initFile, "utf8").trim();
const WIDTHS = [360, 390, 430];
const THEMES = ["light", "dark"];
const PAGES = [
  ["home", "/"],
  ["catalog", "/catalog"],
  ["product", "/product/12"],
  ["orders", "/orders"],
  ["order", "/order/1"],
  ["subscriptions", "/subscriptions"],
  ["profile", "/profile"],
  ["referral", "/referral"],
  ["support", "/support"],
];

function telegramStub({ initData, scheme }) {
  const noop = () => {};
  const button = { show: noop, hide: noop, onClick: noop, offClick: noop, isVisible: false };
  window.Telegram = {
    WebApp: {
      initData,
      initDataUnsafe: {},
      version: "9.1",
      platform: "android",
      colorScheme: scheme,
      themeParams: {},
      isVersionAtLeast: () => false,
      ready: noop,
      expand: noop,
      close: noop,
      disableVerticalSwipes: noop,
      setHeaderColor: noop,
      setBackgroundColor: noop,
      setBottomBarColor: noop,
      onEvent: noop,
      offEvent: noop,
      openLink: noop,
      openTelegramLink: noop,
      showAlert: (_m, cb) => cb?.(),
      showConfirm: (_m, cb) => cb?.(true),
      BackButton: button,
      MainButton: button,
      HapticFeedback: { impactOccurred: noop, notificationOccurred: noop, selectionChanged: noop },
    },
  };
}

fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const errors = [];
for (const theme of THEMES) {
  for (const width of WIDTHS) {
    const ctx = await browser.newContext({
      viewport: { width, height: 800 },
      deviceScaleFactor: 1,
      colorScheme: theme,
      locale: "uz-UZ",
    });
    await ctx.addInitScript(telegramStub, { initData, scheme: theme });
    // The real SDK would replace the stub; nothing leaves the machine.
    await ctx.route(/telegram\.org/, (r) => r.fulfill({ status: 200, contentType: "text/javascript", body: "" }));
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(`${width}/${theme}: ${e.message}`));
    page.on("console", (m) => m.type() === "error" && errors.push(`${width}/${theme}: ${m.text()}`));
    for (const [name, url] of PAGES) {
      await page.goto(base + url);
      await page.waitForLoadState("networkidle");
      await page.waitForTimeout(700);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      if (overflow) errors.push(`${width}/${theme}/${name}: horizontal overflow`);
      await page.screenshot({ path: path.join(out, `${name}-${width}-${theme}.png`) });
    }
    await ctx.close();
  }
}
await browser.close();
if (errors.length) {
  console.error(errors.join("\n"));
  process.exitCode = 1;
}
console.log("screenshots written to", out);
