const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.platform === "win32" ? { channel: "msedge" } : {}),
  });
  try {
    const p = await browser.newPage();
    p.setDefaultTimeout(12000);
    const errors = [];
    p.on("pageerror", (e) => errors.push(String(e)));
    const btn = (name) => p.getByRole("button", { name, exact: true }).first();
    const click = (name) => btn(name).click();
    await p.goto("http://127.0.0.1:8766/");
    for (const width of [320, 375, 1280]) {
      await p.setViewportSize({ width, height: 880 });
      for (const name of [
        "Home",
        "Settings",
        "Download Manager",
        "Download History",
        "About",
        "Home",
      ]) {
        await click(name);
        await p.waitForTimeout(320);
        assert(
          await p.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
          name + width,
        );
      }
      await p.getByText(/Made with/).waitFor();
      if (width !== 320)
        await p.screenshot({
          path: "screens/" + width + ".png",
          fullPage: true,
        });
    }
    await click("Toggle theme");
    await p.locator("html.light").waitFor();
    await click("Toggle theme");
    async function fetch(id) {
      await p.getByLabel("YouTube URL").fill("https://youtu.be/" + id);
      await click("Fetch Media");
      await p.getByText("Synthetic test", { exact: true }).first().waitFor();
    }
    await fetch("slow1234567");
    await click("Audio");
    await click("MP3 Universal");
    await p.getByText("MP3 bitrate").waitFor();
    await click("Video Only");
    await click("Download Video Only");
    await click("Download Manager");
    await click("Pause");
    await btn("Resume").waitFor();
    await p.reload();
    await click("Download Manager");
    await btn("Resume").waitFor();
    await p.waitForTimeout(550);
    await p.screenshot({ path: "screens/manager.png", fullPage: true });
    await click("Resume All");
    await click("Pause");
    await btn("Resume").waitFor();
    await click("Resume");
    await btn("Pause").waitFor();
    await click("Pause All");
    await btn("Resume").waitFor();
    await click("Cancel");
    await p.getByText(/Video Only.*Cancelled/).waitFor();
    await click("Remove");
    await click("Home");
    await fetch("fail1234567");
    await click("Video");
    await p.getByLabel("Video quality").selectOption("v.mp4");
    await p.getByLabel("Output format").selectOption("MP4");
    await click("Download Video");
    await click("Retry");
    await p.getByRole("progressbar").first().waitFor();
    const link = p.getByRole("link", { name: "Download Video" });
    await link.waitFor();
    const download = p.waitForEvent("download");
    await link.click();
    assert((await download).suggestedFilename().endsWith(".mp4"));
    await click("Download History");
    await p.locator("article").getByText(/180p/).waitFor();
    assert.deepEqual(errors, []);
    console.log("Browser PASS");
  } finally {
    await browser.close();
  }
})();
