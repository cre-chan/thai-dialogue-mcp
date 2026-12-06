import asyncio
import io
import json
import wave
from types import SimpleNamespace

import numpy as np
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from thai_dialogue_mcp.providers import (
    DailyQuota,
    GeminiEngine,
    ProviderError,
    ProviderPool,
    decode_audio,
)
from thai_dialogue_mcp.server import create_server


def test_raw_pcm_mime_and_wav_decode():
    pcm = np.array([0, 1000, -1000], dtype="<i2").tobytes()
    raw = decode_audio(pcm, "audio/L16;codec=pcm;rate=24000")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm)
    np.testing.assert_array_equal(raw, decode_audio(buffer.getvalue(), "audio/wav"))


@pytest.mark.parametrize(
    "data,mime",
    [
        (b"", "audio/L16"),
        (b"x", "audio/L16"),
        (b"xx", "audio/mpeg"),
        (b"xx", "audio/L16;rate=16000"),
        (b"xx", "audio/L16;channels=2"),
    ],
)
def test_invalid_audio_rejected(data, mime):
    with pytest.raises(ProviderError):
        decode_audio(data, mime)


def test_daily_quota_persists_and_reserves_whole_dialogue(tmp_path):
    path = tmp_path / "usage.db"
    DailyQuota(path, 5).reserve(3)
    with pytest.raises(ProviderError, match="3 reserved, 3 needed"):
        DailyQuota(path, 5).reserve(3)
    DailyQuota(path, 5).reserve(2)
    with pytest.raises(ProviderError):
        DailyQuota(path, 5).reserve(1)


def test_missing_key_and_unsupported_lite_model(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)
    with pytest.raises(ProviderError, match="GEMINI_API_KEY"):
        GeminiEngine(DailyQuota(tmp_path / "usage.db", 5))
    monkeypatch.setenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts")
    with pytest.raises(ProviderError, match="Flash-Lite"):
        GeminiEngine(DailyQuota(tmp_path / "usage.db", 5))


def stream_part(data, mime="audio/L16;rate=24000"):
    return SimpleNamespace(inline_data=SimpleNamespace(data=data, mime_type=mime))


def test_gemini_consumes_every_part_and_chunk(tmp_path, monkeypatch):
    pytest.importorskip("google.genai")
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)
    calls = []
    pcm = np.array([100, -100, 200, -200], dtype="<i2").tobytes()

    def stream(**kwargs):
        calls.append(kwargs)
        yield SimpleNamespace(parts=None)
        yield SimpleNamespace(parts=[SimpleNamespace(inline_data=None), stream_part(pcm[:3])])
        yield SimpleNamespace(parts=[stream_part(pcm[3:5]), stream_part(pcm[5:])])

    client = SimpleNamespace(models=SimpleNamespace(generate_content_stream=stream))
    engine = GeminiEngine(DailyQuota(tmp_path / "usage.db", 10), client=client)
    result = engine.synthesize("สวัสดีค่ะ", "Fola")
    np.testing.assert_array_equal(result, decode_audio(pcm, "audio/L16"))
    assert len(calls) == 1
    assert calls[0]["model"] == "gemini-3.8-flash-tts"
    assert calls[0]["contents"][0].parts[0].text == "สวัสดีค่ะ"
    assert calls[0]["config"].speech_config.voice_config.prebuilt_voice_config.voice_name == "Fola"


def test_gemini_quota_error_does_not_retry_or_fallback(tmp_path, monkeypatch):
    pytest.importorskip("google.genai")
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)
    calls = []

    class QuotaError(Exception):
        code = 429

    def stream(**kwargs):
        calls.append(kwargs)
        raise QuotaError("Do not echo API keys or provider details")

    engine = GeminiEngine(
        DailyQuota(tmp_path / "usage.db", 10),
        client=SimpleNamespace(models=SimpleNamespace(generate_content_stream=stream)),
    )
    with pytest.raises(ProviderError) as caught:
        engine.synthesize("สวัสดีค่ะ", "Fola")
    assert caught.value.code == "quota_exceeded"
    assert "API keys" not in str(caught.value)
    assert len(calls) == 1


def test_gemini_client_disables_retries_and_vertex(tmp_path, monkeypatch):
    genai = pytest.importorskip("google.genai")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-never-transmitted")
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)
    captured = []
    monkeypatch.setattr(genai, "Client", lambda **kwargs: captured.append(kwargs) or object())
    GeminiEngine(DailyQuota(tmp_path / "usage.db", 10))
    assert captured[0]["vertexai"] is False
    assert captured[0]["http_options"].api_version == "v1beta"
    assert captured[0]["http_options"].retry_options.attempts == 1


def test_local_gemini_cap_blocks_entire_dialogue_before_network(tmp_path, monkeypatch):
    pytest.importorskip("google.genai")
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)
    monkeypatch.setattr("thai_dialogue_mcp.providers.module_installed", lambda name: True)
    calls = []
    client = SimpleNamespace(
        models=SimpleNamespace(generate_content_stream=lambda **kw: calls.append(kw))
    )
    engine = GeminiEngine(DailyQuota(tmp_path / "usage.db", 1), client=client)
    pool = ProviderPool(tmp_path)
    pool.engines["gemini"] = engine
    from thai_dialogue_mcp.audio import DialogueRequest, Turn

    request = DialogueRequest(
        provider="gemini",
        turns=[Turn(speaker="A", text="สวัสดีค่ะ"), Turn(speaker="B", text="สวัสดีครับ")],
    )
    with pytest.raises(ProviderError) as caught:
        pool.render(request)
    assert caught.value.code == "local_quota_exceeded"
    assert not calls


def test_offline_blocks_gemini_before_import_or_api_call(tmp_path):
    with pytest.raises(ProviderError) as caught:
        ProviderPool(tmp_path, offline=True).engine("gemini")
    assert caught.value.code == "offline_provider"


def test_mcp_reports_provider_errors_without_writing_audio(tmp_path):
    class FailedRenderer:
        def render(self, request):
            raise ProviderError("quota_exceeded", "Daily limit reached")

    async def run():
        server = create_server(renderer=FailedRenderer(), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            result = await client.call_tool(
                "synthesize_thai_dialogue",
                {
                    "provider": "gemini",
                    "turns": [
                        {"speaker": "A", "text": "สวัสดีค่ะ"},
                        {"speaker": "B", "text": "สวัสดีครับ"},
                    ],
                },
            )
            assert result.isError
            assert json.loads(result.content[0].text)["error"] == "quota_exceeded"
            assert not list(tmp_path.iterdir())

    asyncio.run(run())
