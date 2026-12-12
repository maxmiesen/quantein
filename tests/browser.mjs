import { chromium } from "../web/node_modules/playwright/index.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
const browser = await chromium.launch({
  args: ["--enable-unsafe-swiftshader"],
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  const errors = [];
  page.on("pageerror", (e) => {
    errors.push(e.message);
    console.log("Page error", e.message);
  });
  page.on("console", (m) => {
    if (m.type() === "error") console.log(m.text().slice(0, 320));
  });
  page.on("response", (r) => {
    if (!r.ok() && r.status() !== 304) console.log(r.status(), r.url());
  });
  const url = "http://127.0.0.1:3000/";
  await page.goto(url);
  await page
    .locator("canvas[data-loaded=true]")
    .first()
    .waitFor({ timeout: 18000 })
    .catch(() => {});
  await page.waitForTimeout(1300);
  console.log((await page.locator("body").innerText()).slice(0, 900));
  fs.mkdirSync(".local", { recursive: true });
  await page.screenshot({ path: ".local/workspace.png" });
  assert.ok(await page.locator("canvas[data-loaded=true]").count());
  const button = (name) => page.getByRole("button", { name, exact: true });
  const send = async (text) => {
    await page.getByLabel("Ask Quantein").fill(text);
    await button("Send").click();
  };
  await button("Benzene").click();
  await page.getByText(/78.11 Da/).waitFor();
  await page.waitForTimeout(350);
  await button("Show complex").click();
  await button("Ball & stick").click();
  await page.waitForTimeout(800);
  await button("Surface").click();
  await page.waitForTimeout(1100);
  await button("Cartoon").click();
  await page.waitForTimeout(700);
  assert.equal(await page.locator(".error").count(), 0);
  const canvas = page.locator(".canvas canvas");
  const bounds = await canvas.boundingBox();
  for (const [x, y] of [
    [0.5, 0.5],
    [0.5, 0.6],
    [0.46, 0.55],
    [0.55, 0.6],
    [0.49, 0.45],
  ]) {
    await page.mouse.click(
      bounds.x + x * bounds.width,
      bounds.y + y * bounds.height,
    );
    await page.waitForTimeout(220);
    if (await page.getByTitle("Clear selections").count()) break;
  }
  await page.getByTitle("Clear selections").click({ timeout: 3000 });
  await page.waitForTimeout(500);
  await button("Identify binding pockets").click();
  await page.locator(".hit").first().waitFor();
  await button("T4 lysozyme").click();
  await send("Run both docking engines and compare their predictions.");
  await page.getByText("Docking setup").waitFor();
  await page.screenshot({ path: ".local/setup.png" });
  await page.getByText("Approve & run 4 calculations").click();
  await page
    .getByText("Pose comparison", { exact: true })
    .waitFor({ timeout: 90000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: ".local/results.png" });
  assert.equal(await page.locator(".results > section").count(), 4);
  assert.equal(await page.locator(".compare").count(), 2);
  assert.ok((await page.getByText(/PoseBusters/).count()) >= 1);
  await page.locator(".matrix button").first().click();
  await button("Close comparison").click();
  await page.waitForTimeout(1000);
  await button("Focus binding site").click();
  await page.waitForTimeout(700);
  await page.screenshot({ path: ".local/pose.png" });
  await send("Compare these results");
  await page.getByText(/top poses differ/).waitFor();
  const [zip] = await Promise.all([
    page.waitForEvent("download"),
    page.getByText("Export", { exact: true }).click(),
  ]);
  await zip.saveAs(".local/session.zip");
  assert.deepEqual(errors, []);
  await send("Screen 10,000 molecules against this protein.");
  await page.getByText("Screening campaign", { exact: true }).waitFor();
  await page
    .getByLabel("Upload SMILES library")
    .setInputFiles("tests/data/l99a.smi");
  await page.getByLabel("Project library").waitFor();
  await page.getByLabel("Pilot", { exact: true }).fill("2");
  await page.getByLabel("Total Vina").fill("3");
  await page.screenshot({ path: ".local/screen.png" });
  await page.getByText("Approve & run up to 4 calculations").click();
  await page
    .getByText("Vina ranking", { exact: true })
    .waitFor({ timeout: 100000 });
  assert.equal(await page.locator(".ranking button").count(), 3);
  await page.locator(".ranking button").last().click();
  await page.waitForTimeout(650);
  await send("Show me the 20 most promising candidates");
  await page.getByText(/afvs · 3 of 3 scored/).waitFor();
  await page.screenshot({ path: ".local/ranking.png" });
  assert.deepEqual(errors, []);
  await button("Toggle theme").click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await page.locator("canvas[data-loaded=true]").first().waitFor();
  await page.waitForTimeout(700);
  await page.screenshot({ path: ".local/phone.png" });
  assert.equal(await page.locator(".error").count(), 0);
  console.log(
    "Workspace, cavity search, agent, batch docking, comparison and ZIP passed.",
  );
} finally {
  await browser.close();
}
