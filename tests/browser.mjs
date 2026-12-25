import assert from "node:assert/strict";
import { chromium } from "playwright-core";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { existsSync } from "node:fs";
const app = existsSync("dist/skyalarm.html");
const server = spawn(
  process.env.PYTHON || "python3",
  [
    "-m",
    "skyreceiver",
    "--demo",
    "--port",
    "0",
    ...(app ? ["--app", "dist"] : []),
  ],
  { stdio: ["ignore", "pipe", "inherit"] },
);
let browser;
try {
  const [line] = await once(server.stdout, "data");
  const root = line.toString().trim().split(" ").pop();
  browser = await chromium.launch({ channel: "chrome", headless: true });
  const errors = [];
  for (const width of [390, 1180]) {
    const page = await browser.newPage({
      viewport: { width, height: 860 },
      serviceWorkers: "block",
    });
    page.setDefaultTimeout(5000);
    page.on("pageerror", (err) => errors.push(err.message));
    const external = [];
    await page.route("**/*", (route) => {
      const url = route.request().url();
      if (!url.startsWith(root)) {
        external.push(url);
        return route.abort();
      }
      return route.continue();
    });
    await page.goto(root);
    await page.waitForSelector(".row.drone");
    assert.equal(await page.locator(".row").count(), 2);
    assert.ok(
      await page.evaluate(() => document.body.scrollWidth <= innerWidth),
    );
    if (app) {
      await page.goto(root + "skyalarm.html");
      await page.click("#splash-default");
      await page.waitForFunction(() => AV.lastPlanes?.length === 2);
      assert.ok(
        await page.evaluate(
          () =>
            AV.station.localOnly &&
            !AV.alarmOn &&
            AV.lastPlanes.every((a) => a.test),
        ),
      );
      assert.equal(await page.locator(".leaflet-marker-icon").count(), 2);
      assert.deepEqual(external, []);
      // Simulate one cooperative drone without transmitting or leaving this browser.
      await page.route("**/api/v1/traffic", async (route) => {
        const doc = await (await route.fetch()).json();
        doc.demo = false;
        doc.targets[0].test = false;
        await route.fulfill({ json: doc });
      });
      await page.locator("#av-bars button").first().click();
      assert.equal(await page.evaluate(() => AV.alarmOn), false);
      await page.route("**/.netlify/functions/*", (route) =>
        route.fulfill({ status: 503, body: "offline" }),
      );
      await page.goto(root + "skyalarm.html?mode=hybrid");
      await page.click("#splash-default");
      await page.waitForFunction(
        () => AV.health?.adsbFails >= 1 && AV.lastPlanes?.length === 2,
      );
      assert.equal(await page.evaluate(() => AV.alarmOn), false);
      await page.route("**/api/v1/traffic", (route) => route.abort());
      await page.waitForFunction(() => AV.lastPlanes?.length === 0);
      assert.equal(await page.evaluate(() => AV.alarmOn), false);
    }
    await page.close();
  }
  assert.deepEqual(errors, []);
  console.log(
    "Passed desktop and mobile dashboard checks" +
      (app ? " and SkyAlarm local/hybrid checks" : ""),
  );
} finally {
  server.kill();
  await browser?.close();
}
