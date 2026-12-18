// Optional integration test: node --test tests/player.cjs with Playwright and Chromium.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { chromium } = require("playwright");

const html = readFileSync(__dirname + "/../src/thai_dialogue_mcp/player.html", "utf8");

// A two-second PCM clip generated entirely in memory.
function clip() {
  const sampleRate = 16000;
  const size = sampleRate * 2 * 2;
  const wav = Buffer.alloc(44 + size);
  wav.write("RIFF");
  wav.writeUInt32LE(size + 36, 4);
  wav.write("WAVEfmt ", 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(sampleRate, 24);
  wav.writeUInt32LE(sampleRate * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write("data", 36);
  wav.writeUInt32LE(size, 40);
  for (let i = 0; i < size / 2; i++) {
    wav.writeInt16LE(Math.round(1000 * Math.sin(i * Math.PI / 40)), 44 + 2 * i);
  }
  return wav.toString("base64");
}

test("listen without network, disk-backed audio, or a visible script", async t => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  t.after(() => browser.close());
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    errors.push("unexpected network request");
    return route.abort();
  });
  await page.route("https://host.invalid/", route => route.fulfill({
    contentType: "text/html", body: '<iframe sandbox="allow-scripts"></iframe>'
  }));
  await page.goto("https://host.invalid/");
  await page.evaluate(({ html, audio }) => {
    const iframe = document.querySelector("iframe");
    const send = msg => iframe.contentWindow.postMessage({ jsonrpc: "2.0", ...msg }, "*");
    window.addEventListener("message", ({ data }) => {
      if (data.method === "ui/initialize") {
        send({ id: data.id, result: { protocolVersion: data.params.protocolVersion } });
      } else if (data.method === "ui/notifications/initialized") {
        send({ method: "ui/notifications/tool-input",
               params: { arguments: { turns: [{ text: "SECRET" }] } } });
        send({ method: "ui/notifications/tool-result", params: { _meta: { audioBase64: audio } } });
      }
    });
    iframe.srcdoc = html;
  }, { html, audio: clip() });
  const frame = page.frames()[1];
  const play = frame.getByRole("button");
  const seek = frame.getByRole("slider");
  const progress = () => frame.waitForFunction(() => Number(document.querySelector("input").value) > 0.1);
  await play.click();
  await progress();
  assert.doesNotMatch(await frame.locator("body").innerText(), /SECRET/);
  await play.click();
  assert.equal(await play.innerText(), "再生");
  await seek.press("Home");
  assert.equal(await seek.inputValue(), "0");
  await play.click();
  await progress();
  await frame.getByRole("button", { name: "再生", exact: true }).waitFor();
  assert.equal(await seek.inputValue(), "0");
  assert.deepEqual(errors, []);
});
