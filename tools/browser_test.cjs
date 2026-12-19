// Optional browser acceptance on the paired Windows gateway. No captures stored.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
(async () => {
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const p = await browser.newPage({ ignoreHTTPSErrors: true });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text());
    });
    await p.goto("https://127.0.0.1:8443/");
    await p.fill(
      "#password",
      fs
        .readFileSync(path.join(__dirname, "../.state/admin.txt"), "utf8")
        .trim(),
    );
    await p.click("#signin button[type=submit]");
    await p.waitForSelector("#live:not([hidden])");
    await p.waitForFunction(
      () => document.getElementById("live").naturalWidth === 640,
    );
    for (const width of [1380, 1080, 960, 768, 412, 390, 360, 320]) {
      await p.setViewportSize({ width, height: 840 });
      assert.equal(
        await p.evaluate(() => document.documentElement.scrollWidth),
        width,
      );
    }
    await p.setViewportSize({ width: 390, height: 840 });
    await p.click("#parcelPanel");
    await p.waitForSelector("#events > *");
    assert.equal(await p.locator(".event:not(.package)").count(), 0);
    await p.click("#refine");
    await p.fill("#day", "2099-01-01");
    await p.waitForSelector("#events p");
    assert.equal(await p.locator(".event").count(), 0);
    await p.click("#reset");
    await p.click('[data-group=""]');
    await p.click("#settings");
    const editor = await p.locator("#editor").boundingBox();
    await p.mouse.move(editor.x + 30, editor.y + 90);
    await p.mouse.down();
    await p.mouse.move(editor.x + 230, editor.y + 145);
    await p.mouse.up();
    assert.ok(Number((await p.inputValue("#zone")).split(",")[2]) > 0.55);
    await p.click("#clearZone");
    assert.equal(await p.inputValue("#zone"), "0.08,0.55,0.84,0.43");
    await p.click("#prefs [data-close]");
    await p.click("#reply");
    assert.equal(await p.locator("#choices button").count(), 3);
    await p.click("#phrases [data-close]");
    await p.click("#theme");
    assert.ok(await p.locator("html.dark").count());
    await p.click("#theme");
    await p.click("#exit");
    await p.waitForSelector("#login");
    assert.deepEqual(errors, []);
    console.log(
      "PASS: sizes, parcel tab, empty dates, zone drawing, reply options, theme, logout",
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
