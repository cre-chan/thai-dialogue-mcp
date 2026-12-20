// Optional integration test: node --test tests/player.cjs with Playwright and Chromium.
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const { execFileSync } = require("node:child_process");
const { readFileSync } = require("node:fs");
const { chromium } = require("playwright");

const html = readFileSync(__dirname + "/../src/thai_dialogue_mcp/player.html", "utf8");

// A two-second PCM clip generated entirely in memory.
function clip(sampleRate = 16000, size = sampleRate * 2 * 2) {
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

let browser;
before(async () => {
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, timeout: 15000 });
});
after(() => browser?.close());

async function mount(t, result, initialGlobals, card = html) {
  const page = await browser.newPage();
  t.after(() => page.close());
  page.setDefaultTimeout(5000);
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
  await page.evaluate(({ html, result, initialGlobals }) => {
    const iframe = document.querySelector("iframe");
    const send = msg => iframe.contentWindow.postMessage({ jsonrpc: "2.0", ...msg }, "*");
    window.addEventListener("message", ({ data }) => {
      if (data.method === "ui/initialize") {
        send({ id: data.id, result: { protocolVersion: data.params.protocolVersion } });
      } else if (data.method === "ui/notifications/initialized") {
        send({ method: "ui/notifications/tool-input",
               params: { arguments: { turns: [{ text: "SECRET" }] } } });
        if (result) send({ method: "ui/notifications/tool-result", params: result });
      }
    });
    iframe.srcdoc = initialGlobals ? html.replace("<script>",
      "<script>window.openai = " + JSON.stringify(initialGlobals) + ";</script><script>") : html;
  }, { html: card, result, initialGlobals });
  const frame = page.frames()[1];
  await frame.locator("summary").click();
  await frame.locator("pre").filter({ hasText: "初期化応答：あり" }).waitFor({ timeout: 4000 });
  t.after(() => assert.deepEqual(errors, []));
  return frame;
}

test("listen without network, disk-backed audio, or a visible script", async t => {
  const frame = await mount(t, { _meta: { audioBase64: clip() } });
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
});

// Opt in with a Python interpreter containing the test dependencies and soundfile.
// Read the exact v1.5 card from Git, without maintaining a second copy of the player.
test("cached v1.5 plays the current MCP's FLAC response", {
  skip: !process.env.THAI_TEST_PYTHON
}, async t => {
  const legacy = execFileSync("git", [
    "show", "40daac3d37fd93924b9370c91e31632f0133ba2d:src/thai_dialogue_mcp/player.html"
  ], { cwd: __dirname, encoding: "utf8" });
  const output = execFileSync(process.env.THAI_TEST_PYTHON, ["-c", `
import asyncio, sys
sys.path.insert(0, "../src")
from test_audio import FakeEngine, create_server, create_connected_server_and_client_session, turns

async def run():
    server = create_server(renderer=FakeEngine(12))
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool("synthesize_thai_dialogue", {
            "turns": [t.model_dump() for t in turns()], "save_files": False,
        })
        assert not result.isError and result.meta["wire_format"] == "flac"
        print(result.model_dump_json(by_alias=True, exclude_none=True))

asyncio.run(run())
`], { cwd: __dirname, encoding: "utf8", maxBuffer: 2 * 1024 * 1024 });
  const frame = await mount(t, JSON.parse(output), null, legacy);
  assert.match(await frame.locator("summary").innerText(), /v1\.5/);
  const report = frame.locator("pre");
  await report.filter({ hasText: "デコード成功" }).waitFor();
  assert.match(await report.innerText(), /ハッシュ一致/);
  await frame.getByRole("button").click();
  await frame.waitForFunction(() => Number(document.querySelector("input").value) > 0.1);
});

const audio = clip();
const block = { type: "audio", mimeType: "audio/wav", data: audio };
test("initialization and tool input alone are not a result", async t => {
  const frame = await mount(t, null);
  const report = await frame.locator("pre").innerText();
  assert.match(report, /tool-result：未受信/);
  assert.match(report, /toolResponseMetadata：未受信/);
  assert.match(report, /toolOutput：未受信/);
  assert.ok(await frame.getByRole("button").isDisabled());
});

const cases = [
  ["WAV data URL", { _meta: { audioBase64: "data:audio/wav;base64," + audio } },
    null, "tool-result $._meta.audioBase64"],
  ["URL-safe Base64", { _meta: { audioBase64: Buffer.from(audio, "base64").toString("base64url") } },
    null, "tool-result $._meta.audioBase64"],
  ["serialized MCP result", null,
    { toolResponseMetadata: { call_tool_result: JSON.stringify({ _meta: { audioBase64: audio } }) } },
    "toolResponseMetadata $.call_tool_result._meta.audioBase64"],
  ["audio with no MIME field", { content: [{ type: "audio", data: audio }] },
    null, "tool-result $.content[0].data"],
  ["AudioContent", { content: [block] }, null, "tool-result $.content[0].data"],
  ["structured result", { result: { structuredContent: { audioBase64: audio } } },
    null, "tool-result $.result.structuredContent.audioBase64"],
  ["invalid metadata with valid fallback", { _meta: { audioBase64: "bad!" }, content: [block] },
    null, "tool-result $.content[0].data"],
  ["restored output", null, { toolOutput: { mcp_tool_result: { _meta: { audioBase64: audio } } } },
    "toolOutput $.mcp_tool_result._meta.audioBase64"],
  ["parallel metadata", null, { toolResponseMetadata: { audioBase64: audio, call_tool_result: {} } },
    "toolResponseMetadata $.audioBase64"],
];

test("desktop toolOutput with a truncated middle reports the missing parts", async t => {
  const parts = clip(24000, 902924 - 44).match(/.{1,8192}/g);
  assert.equal(parts.length, 147);
  parts.splice(63, 21, parts[63] + "... SECRET chars truncated ..." + parts[83]);
  const frame = await mount(t, { content: [{ type: "text", text: "SECRET" }] }, {
    toolOutput: { _meta: { audio_bytes: 902924, audioBase64Parts: parts } }
  });
  const info = await frame.locator("pre").innerText();
  assert.match(info, /分割数不一致（受信 127 \/ 期待値 147）/);
  assert.doesNotMatch(info, /SECRET/);
  assert.ok(await frame.getByRole("button").isDisabled());
});

for (const scenario of ["intact", "truncated", "replaced", "corrupt"]) {
  test("902924-byte multipart WAV: " + scenario, async t => {
    const encoded = clip(24000, 902924 - 44);
    const parts = encoded.match(/.{1,8192}/g);
    const digest = createHash("sha256").update(encoded, "base64").digest("hex").slice(0, 16);
    if (scenario === "truncated") parts.pop();
    if (scenario === "replaced") parts[0] = "[SECRET]";
    if (scenario === "corrupt") parts[1] = (parts[1][0] === "A" ? "B" : "A") + parts[1].slice(1);
    const meta = { audio_bytes: 902924, wav_sha256: digest, audioBase64Parts: parts };
    const frame = await mount(t, { _meta: meta }, { toolResponseMetadata: meta });
    const expected = { intact: "デコード成功", truncated: "サイズ不一致",
      replaced: "形式不正", corrupt: "ハッシュ不一致" }[scenario];
    const report = frame.locator("pre");
    await report.filter({ hasText: expected }).waitFor();
    const info = await report.innerText();
    assert.ok(info.includes("期待値 1203900 文字"));
    assert.ok(!info.includes("SECRET") && !info.includes(encoded.slice(0, 20)));
    if (scenario === "intact") assert.ok(info.includes("ハッシュ一致"));
    assert.equal(await frame.getByRole("button").isEnabled(), scenario === "intact");
  });
}
for (const [name, result, globals, path] of cases) {
  test(name, async t => {
    const frame = await mount(t, result, globals);
    await frame.locator("pre").filter({ hasText: "デコード成功" }).waitFor({ timeout: 4000 });
    const report = await frame.locator("pre").innerText();
    assert.ok(report.includes(path));
    assert.ok(report.includes("64044 バイト"));
    assert.ok(await frame.getByRole("button").isEnabled());
    assert.ok(!report.includes(audio.slice(0, 20)));
  });
}

test("empty envelopes vs generated audio, and late globals without an event", async t => {
  const frame = await mount(t, {
    _meta: {}, structuredContent: { audio_bytes: 64044, saved: false }, content: []
  }, { toolOutput: {}, toolResponseMetadata: {} });
  const report = frame.locator("pre");
  await report.filter({ hasText: "生成時のサイズ：64044 バイト" }).waitFor();
  assert.match(await report.innerText(), /\._meta \{0\}.*\.content \[0\].*音声なし/);
  assert.ok(await frame.getByRole("button").isDisabled());
  await frame.evaluate(audio => {
    window.openai.toolResponseMetadata = { mcp_tool_result: { _meta: { audioBase64: audio } } };
  }, audio);
  await frame.locator("summary").click();
  await frame.locator("summary").click();
  await report.filter({ hasText: "デコード成功" }).waitFor();
  assert.ok(await frame.getByRole("button").isEnabled());
});

test("private text-only result, delayed globals, and duplicate notifications", async t => {
  const frame = await mount(t, {
    content: [{ type: "text", text: "SECRET" }],
    structuredContent: { SECRET_KEY: "SECRET", turns: [{ text: "SECRET" }] },
    arguments: { audioBase64: audio }
  });
  const report = frame.locator("pre");
  await report.filter({ hasText: "content[0] (text)" }).waitFor({ timeout: 4000 });
  assert.ok(await frame.getByRole("button").isDisabled());
  assert.match(await report.innerText(), /音声なし/);
  const update = globals => frame.evaluate(globals => {
    window.dispatchEvent(new CustomEvent("openai:set_globals", { detail: { globals } }));
  }, globals);
  await update({ toolOutput: { structuredContent: { audioBase64: audio } } });
  await report.filter({ hasText: "デコード成功" }).waitFor({ timeout: 4000 });
  await frame.getByRole("button").click();
  await update({ toolResponseMetadata: { audioBase64: audio }, toolOutput: { text: "SECRET" } });
  assert.equal(await frame.getByRole("button").innerText(), "一時停止");
  const body = await frame.locator("body").innerText();
  assert.ok(!body.includes("SECRET") && !body.includes(audio.slice(0, 20)));
});

test("invalid WAV and generation errors do not enable playback", async t => {
  const frame = await mount(t, { isError: true, _meta: { audioBase64: audio } });
  await frame.locator("pre").filter({ hasText: "isError" }).waitFor({ timeout: 4000 });
  assert.ok(await frame.getByRole("button").isDisabled());
  await frame.evaluate(() => window.dispatchEvent(new CustomEvent("openai:set_globals", {
    detail: { globals: { toolResponseMetadata: { audioBase64: "AAAA" } } }
  })));
  await frame.locator("pre").filter({ hasText: "3 バイト · デコード失敗" }).waitFor({ timeout: 4000 });
  assert.ok(await frame.getByRole("button").isDisabled());
});
