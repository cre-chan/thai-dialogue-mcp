import asyncio
import base64
import hashlib
import io
import json
import sys
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import ValidationError

from thai_dialogue_mcp.audio import DialogueRequest, RenderedAudio, Turn, render_dialogue
from thai_dialogue_mcp.server import create_server


def turns():
    return [Turn(speaker="A", text="สวัสดีค่ะ"), Turn(speaker="B", text="สวัสดีครับ")]


class FakeEngine:
    sample_rate = 16000

    def __init__(self, seconds):
        self.seconds = seconds

    def synthesize(self, text, voice):
        return np.full(round(self.seconds * self.sample_rate), 0.1, dtype=np.float32)

    def render(self, request):
        return render_dialogue(request, self)


def test_wav_timing_includes_only_inter_turn_pauses():
    rendered = render_dialogue(DialogueRequest(turns=turns()), FakeEngine(6))
    with wave.open(io.BytesIO(rendered.wav)) as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 16000
        assert wav.getnframes() / wav.getframerate() == 12.25
    assert rendered.duration_seconds == 12.25
    assert rendered.timeline[1]["start_seconds"] == 6.25
    assert rendered.timeline[-1]["end_seconds"] == rendered.duration_seconds


@pytest.mark.parametrize("text", ["hello", "", "สวัสดี<script>", "กาแฟ 123"])
def test_reject_unsupported_text(text):
    with pytest.raises(ValidationError):
        Turn(speaker="A", text=text)


def test_reject_non_alternating_speakers():
    with pytest.raises(ValidationError, match="Alternate"):
        DialogueRequest(turns=[turns()[0], turns()[0]])


@pytest.mark.parametrize("seconds,ok", [(4, False), (6, True), (16, False)])
def test_mcp_roundtrip_duration_audio_and_output(tmp_path, seconds, ok):
    async def run():
        server = create_server(renderer=FakeEngine(seconds), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            tools = await client.list_tools()
            assert {t.name for t in tools.tools} == {
                "list_tts_providers",
                "synthesize_thai_dialogue",
            }
            options = await client.call_tool("list_tts_providers", {})
            catalog = json.loads(options.content[0].text)
            assert [p["provider"] for p in catalog["providers"]] == ["wayu", "vachana", "gemini"]
            result = await client.call_tool(
                "synthesize_thai_dialogue",
                {
                    "turns": [t.model_dump() for t in turns()],
                    "target_seconds": 20,
                },
            )
            assert result.isError == (not ok)
            metadata = json.loads(result.content[0].text)
            if ok:
                assert metadata["audio_delivery"] == "meta"
                assert len(result.content) == 1
                wav = base64.b64decode("".join(result.meta["audioBase64Parts"]), validate=True)
                with wave.open(io.BytesIO(wav)) as stream:
                    assert stream.getnframes() / stream.getframerate() == metadata["duration_seconds"]
                assert metadata["saved"] is False
                assert metadata["playback"] == "unconfirmed"
                assert "audio_path" not in metadata and "turns" not in metadata
                assert not list(tmp_path.iterdir())
                assert metadata["voice_count"] == 2
                assert metadata["provider"] == "wayu"
                assert 10 <= metadata["duration_seconds"] <= 30
            else:
                assert metadata["error"] == "duration_out_of_range"
                assert (metadata["suggested_text_ratio"] > 1) == (seconds < 5)
                assert not list(tmp_path.iterdir())
            invalid = await client.call_tool(
                "synthesize_thai_dialogue",
                {
                    "turns": [t.model_dump() for t in turns()],
                    "target_seconds": 31,
                },
            )
            assert invalid.isError

    asyncio.run(run())


@pytest.mark.parametrize(
    "provider,voices",
    [
        ("wayu", ["f_young_clear", "m_young_clear"]),
        ("vachana", ["th_f_1", "th_m_1"]),
        ("gemini", ["Fola", "Charon"]),
    ],
)
def test_speaker_voice_routing(provider, voices):
    class RecordingEngine(FakeEngine):
        def __init__(self, seconds):
            super().__init__(seconds)
            self.seen = []

        def synthesize(self, text, voice):
            self.seen.append(voice)
            return super().synthesize(text, voice)

    engine = RecordingEngine(6)
    result = render_dialogue(DialogueRequest(turns=turns(), provider=provider), engine)
    assert engine.seen == voices
    assert [t["voice"] for t in result.timeline] == voices


def test_unknown_provider_and_voice_rejected():
    with pytest.raises(ValidationError):
        DialogueRequest(turns=turns(), provider="unknown")
    with pytest.raises(ValidationError, match="Unknown vachana voice"):
        DialogueRequest(turns=turns(), provider="vachana", voice_a="unknown_voice")


def test_explicit_voice_overrides():
    request = DialogueRequest(turns=turns(), provider="vachana", voice_a="th_f_2", voice_b="th_m_2")
    assert request.voices == {"A": "th_f_2", "B": "th_m_2"}


@pytest.mark.parametrize("delivery", ["meta", "audio_content"])
def test_player_resource_and_private_listening_result(tmp_path, delivery):
    async def run():
        dest = tmp_path / "missing"
        server = create_server(renderer=FakeEngine(6), output_dir=dest)
        async with create_connected_server_and_client_session(server) as client:
            tool = next(
                t for t in (await client.list_tools()).tools if t.name == "synthesize_thai_dialogue"
            )
            uri = tool.meta["ui"]["resourceUri"]
            delivery_field = tool.inputSchema["properties"]["audio_delivery"]
            assert delivery_field["default"] == "meta"
            assert set(delivery_field["enum"]) == {"meta", "audio_content"}
            assert uri == tool.meta["openai/outputTemplate"]
            options = await client.call_tool("list_tts_providers", {})
            assert json.loads(options.content[0].text)["player_uri"] == uri
            resource = next(r for r in (await client.list_resources()).resources if str(r.uri) == uri)
            card = (await client.read_resource(resource.uri)).contents[0]
            for version in ("v1", "v1.1", "v1.2", "v1.3", "v1.4", "v1.5"):
                legacy = await client.read_resource(f"ui://thai-dialogue/player-{version}.html")
                assert legacy.contents[0].text == card.text
            assert "__PLAYER_ID__" not in card.text
            assert card.mimeType == "text/html;profile=mcp-app"
            assert "ui/notifications/tool-result" in card.text
            assert not card.meta["ui"]["csp"]["connectDomains"]
            script = [t.model_dump() for t in turns()]
            script[0]["translation_ja"] = "未公開の訳"
            result = await client.call_tool(tool.name, {"turns": script, "audio_delivery": delivery})
            assert not result.isError
            assert json.loads(result.content[0].text)["playback"] == "unconfirmed"
            assert not dest.exists()
            if delivery == "meta":
                assert [item.type for item in result.content] == ["text"]
                assert set(result.meta) == set(result.structuredContent) | {"audioBase64Parts", "wire_sha256"}
                for key in ("audio_bytes", "wav_sha256"):
                    assert result.meta[key] == result.structuredContent[key]
                parts = result.meta["audioBase64Parts"]
                assert len(parts) > 1
                assert all(len(part) == 8192 for part in parts[:-1])
                assert 0 < len(parts[-1]) <= 8192
                encoded = "".join(parts)
            else:
                assert not result.meta
                assert [item.type for item in result.content] == ["text", "audio"]
                assert result.content[1].mimeType == "audio/wav"
                encoded = result.content[1].data
            wav = base64.b64decode(encoded, validate=True)
            assert result.model_dump_json(by_alias=True).count(encoded) == (delivery == "audio_content")
            assert result.structuredContent["audio_delivery"] == delivery
            assert result.structuredContent["audio_bytes"] == len(wav)
            assert result.structuredContent["wire_bytes"] == len(wav)
            assert result.structuredContent["wire_format"] == "wav"
            assert result.structuredContent["wav_sha256"] == hashlib.sha256(wav).hexdigest()[:16]
            assert result.structuredContent["saved"] is False
            assert encoded not in json.dumps(result.structuredContent)
            assert encoded not in result.content[0].text
            invalid = await client.call_tool(tool.name, {"turns": script, "audio_delivery": "both"})
            assert invalid.isError and not dest.exists()
            for turn in script:
                assert turn["text"] not in result.model_dump_json()
            assert "未公開の訳" not in result.model_dump_json()
            script[1]["speaker"] = "A"
            error = await client.call_tool(tool.name, {"turns": script})
            assert error.isError
            assert "未公開の訳" not in error.content[0].text
            assert script[0]["text"] not in error.content[0].text
            assert not dest.exists()

    asyncio.run(run())


def card_result(wav_bytes):
    """Send a deterministic mono 24 kHz clip through the actual MCP tool, in memory."""
    samples = (np.sin(np.arange((wav_bytes - 44) // 2) * 0.12) * 18000).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        stream.writeframes(samples.tobytes())
    clip = RenderedAudio(buf.getvalue(), len(samples) / 24000, [])
    assert len(clip.wav) == wav_bytes

    async def run():
        server = create_server(renderer=SimpleNamespace(render=lambda request: clip))
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool(
                "synthesize_thai_dialogue", {"turns": [t.model_dump() for t in turns()]}
            )

    result = asyncio.run(run())
    assert not result.isError
    assert [item.type for item in result.content] == ["text"]
    payload = base64.b64decode("".join(result.meta["audioBase64Parts"]), validate=True)
    assert result.meta["wire_bytes"] == len(payload)
    # Measure the full UTF-8 CallToolResult, including the text, arrays and metadata.
    size = len(result.model_dump_json(by_alias=True, exclude_none=True).encode("utf-8"))
    return clip.wav, payload, result.meta["wire_format"], size


# At/above the compression threshold, the reported 18.81 s case and the 30 s maximum.
@pytest.mark.parametrize("wav_bytes", [720_000, 720_002, 902_924, 1_440_044])
def test_card_result_fits_codex_event_and_preserves_samples(wav_bytes):
    if wav_bytes > 720_000:
        sf = pytest.importorskip("soundfile")
    wav, payload, fmt, size = card_result(wav_bytes)
    assert size <= 1024 * 1024
    if wav_bytes == 720_000:
        assert fmt == "wav" and payload == wav
    else:
        assert fmt == "flac" and len(payload) < len(wav)
        decoded, rate = sf.read(io.BytesIO(payload), dtype="int16")
        assert rate == 24000
        np.testing.assert_array_equal(decoded, np.frombuffer(wav, dtype="<i2", offset=44))


def test_without_flac_large_wav_is_intact_but_can_exceed_codex_event(monkeypatch):
    monkeypatch.setitem(sys.modules, "soundfile", None)
    wav, payload, fmt, size = card_result(902_924)
    assert fmt == "wav" and payload == wav
    assert size > 1024 * 1024


def test_player_uri_tracks_packaged_html_only(tmp_path, monkeypatch):
    source = Path(__file__).parents[1] / "src/thai_dialogue_mcp/player.html"
    original = source.read_bytes()
    updated = original.replace(b"</style>", b"/* new CSS */</style>")
    path = tmp_path / "player.html"
    monkeypatch.setattr("thai_dialogue_mcp.server.files", lambda package: tmp_path)

    async def check(server, expected, old_uri=None):
        digest = hashlib.sha256(expected).hexdigest()
        uri = f"ui://thai-dialogue/player-{digest}.html"
        async with create_connected_server_and_client_session(server) as client:
            tools = (await client.list_tools()).tools
            cards = [
                t for t in tools
                if (t.meta or {}).get("ui") or "openai/outputTemplate" in (t.meta or {})
            ]
            assert cards
            for tool in cards:
                assert tool.meta["ui"]["resourceUri"] == tool.meta["openai/outputTemplate"] == uri
            card = (await client.read_resource(uri)).contents[0]
            assert card.text == expected.decode().replace("__PLAYER_ID__", digest[:12])
            assert f"受信診断 · {digest[:12]}" in card.text
            if old_uri:
                assert uri != old_uri
                fallback = (await client.read_resource(old_uri)).contents[0]
                assert fallback.text == card.text
                assert fallback.mimeType == card.mimeType and fallback.meta == card.meta
            for _ in range(2):
                result = await client.call_tool(
                    "synthesize_thai_dialogue", {"turns": [t.model_dump() for t in turns()]}
                )
                assert not result.isError
                options = await client.call_tool("list_tts_providers", {})
                assert json.loads(options.content[0].text)["player_uri"] == uri
        return uri

    def server(seconds):
        return create_server(renderer=FakeEngine(seconds), output_dir=tmp_path)

    path.write_bytes(original)
    running = server(6)
    uri = asyncio.run(check(server(7), original))
    path.write_bytes(updated)
    assert asyncio.run(check(running, original)) == uri
    asyncio.run(check(server(6), updated, uri))


def test_flac_matches_cached_player_checks_on_both_bridges(tmp_path):
    pytest.importorskip("soundfile")

    async def run():
        server = create_server(renderer=FakeEngine(12), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            args = {"turns": [t.model_dump() for t in turns()], "save_files": False}
            result = await client.call_tool("synthesize_thai_dialogue", args)
            assert not result.isError and [item.type for item in result.content] == ["text"]
            original = json.loads(result.content[0].text)
            encoded = "".join(result.meta["audioBase64Parts"])
            payload = base64.b64decode(encoded, validate=True)
            assert payload.startswith(b"fLaC") and len(payload) < original["audio_bytes"]
            digest = hashlib.sha256(payload).hexdigest()[:16]
            for view in (result.meta, result.structuredContent):
                assert view["audio_bytes"] == view["wire_bytes"] == len(payload)
                assert view["wav_sha256"] == result.meta["wire_sha256"] == digest
                assert view["original_wav_bytes"] == original["audio_bytes"]
                assert view["original_wav_sha256"] == original["wav_sha256"]
            assert "audioBase64Parts" not in result.structuredContent
            assert not list(tmp_path.iterdir())

    asyncio.run(run())


def test_explicit_save_keeps_timeline_only_in_json(tmp_path):
    async def run():
        server = create_server(renderer=FakeEngine(6), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            args = {"turns": [t.model_dump() for t in turns()], "save_files": True}
            result = await client.call_tool("synthesize_thai_dialogue", args)
            assert not result.isError
            meta = json.loads(result.content[0].text)
            assert meta["saved"] and "turns" not in meta
            wav = next(tmp_path.glob("*.wav"))
            assert str(wav) == meta["audio_path"]
            assert wav.read_bytes() == base64.b64decode("".join(result.meta["audioBase64Parts"]))
            saved = json.loads(wav.with_suffix(".json").read_text())
            assert saved["turns"][0]["text"] == args["turns"][0]["text"]
            assert saved["turns"][-1]["end_seconds"] == meta["duration_seconds"]

    asyncio.run(run())


def test_save_failure_returns_audio_without_partial_files(tmp_path, monkeypatch):
    def fail_write(*args, **kwargs):
        raise OSError("private path")

    async def run():
        server = create_server(renderer=FakeEngine(6), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            monkeypatch.setattr(type(tmp_path), "write_text", fail_write)
            args = {"turns": [t.model_dump() for t in turns()], "save_files": True}
            result = await client.call_tool("synthesize_thai_dialogue", args)
            assert not result.isError
            meta = json.loads(result.content[0].text)
            assert not meta["saved"] and meta["save_error"] == "write_failed"
            assert "audio_path" not in meta and "private path" not in result.content[0].text
            assert result.meta["audioBase64Parts"]
            assert not list(tmp_path.iterdir())

    asyncio.run(run())
