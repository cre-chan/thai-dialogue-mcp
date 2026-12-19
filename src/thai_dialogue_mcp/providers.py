from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sqlite3
import sys
import threading
import wave
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .audio import DialogueRequest, RenderedAudio, render_dialogue
from .catalog import (
    CATALOG,
    GEMINI_MODEL,
    VACHANA_MODEL,
    VACHANA_REVISION,
    WAYU_MODEL,
    WAYU_REVISION,
)


class ProviderError(RuntimeError):
    """合成方式ごとの失敗を、MCPクライアントへ安全に返すための例外。"""

    def __init__(self, code: str, message: str):
        """codeは機械判定用のエラー識別子、messageは利用者向けの説明。

        例: code="quota_exceeded"はGeminiの利用上限を表します。
        HTTPステータスコード（429など）とは別の文字列で、MCP応答の
        `error`フィールドへ渡し、dotsが失敗理由を判別できるようにします。
        """
        super().__init__(message)
        self.code = code


def module_installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


class WayuEngine:
    def __init__(self, offline: bool = False):
        import torch
        from huggingface_hub import snapshot_download
        from wayu_tts import ThaiTTS

        torch.set_num_threads(min(torch.get_num_threads(), 4))
        model_dir = snapshot_download(
            WAYU_MODEL,
            revision=WAYU_REVISION,
            local_files_only=offline,
            allow_patterns=["config.json", "model.pth", "voices/*.pt"],
        )
        # This MCP accepts Thai script only, avoiding English frontend auto-downloads.
        self.tts = ThaiTTS.from_pretrained(model_dir, device="cpu", english=None)
        self.sample_rate = self.tts.sample_rate
        # Validate/load the lazily imported Thai frontend during preparation too.
        if not self.tts.phonemize("สวัสดีค่ะ"):
            raise ProviderError("frontend_failed", "Wayu's Thai frontend returned no phonemes.")

    def synthesize(self, text: str, voice: str) -> np.ndarray:
        return self.tts(text, voice=voice, seed=42)


class VachanaEngine:
    def __init__(self, offline: bool = False):
        from huggingface_hub import hf_hub_download

        self.offline = offline
        self.voices = {}
        self.config_path = hf_hub_download(
            VACHANA_MODEL,
            "speaker_config.json",
            revision=VACHANA_REVISION,
            local_files_only=offline,
        )
        self.sample_rate = json.loads(Path(self.config_path).read_text())["audio"]["sample_rate"]

    def load_voice(self, name: str):
        from huggingface_hub import hf_hub_download
        from vachanatts.voice import Voice

        if name not in self.voices:
            model_path = hf_hub_download(
                VACHANA_MODEL,
                f"voices/{name}.onnx",
                revision=VACHANA_REVISION,
                local_files_only=self.offline,
            )
            self.voices[name] = Voice.load(model_path, self.config_path, use_cuda=False)
        return self.voices[name]

    def synthesize(self, text: str, voice: str) -> np.ndarray:
        chunks = list(self.load_voice(voice).synthesize(text))
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        if any(c.sample_rate != self.sample_rate for c in chunks):
            raise ProviderError("invalid_audio", "Vachana returned inconsistent sample rates.")
        return np.concatenate([c.audio_float_array for c in chunks])


def decode_audio(data: bytes, mime_type: str, expected_rate: int = 24000) -> np.ndarray:
    """Decode Google's little-endian PCM or complete WAV, without guessing extensions."""
    media, *parameters = mime_type.lower().split(";")
    if media.strip() in {"audio/wav", "audio/x-wav", "audio/wave"}:
        with wave.open(io.BytesIO(data), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (
                1,
                2,
                expected_rate,
            ):
                raise ProviderError("invalid_audio", "Expected mono 16-bit 24 kHz WAV from Gemini.")
            data = wav.readframes(wav.getnframes())
    elif media.strip() in {"audio/l16", "audio/pcm"}:
        params = dict(p.strip().split("=", 1) for p in parameters if "=" in p)
        if int(params.get("rate", 24000)) != expected_rate or params.get("channels", "1") != "1":
            raise ProviderError("invalid_audio", "Expected mono 24 kHz PCM from Gemini.")
    else:
        raise ProviderError("invalid_audio", f"Unsupported Gemini audio MIME type: {mime_type}")
    if not data or len(data) % 2:
        raise ProviderError("invalid_audio", "Gemini returned empty or incomplete PCM audio.")
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768


class DailyQuota:
    """A local, persistent request cap, NOT a substitute for Google's project billing tier."""

    def __init__(self, path: Path, limit: int):
        self.path, self.limit = path, limit

    def reserve(self, count: int) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        today = datetime.now(UTC).date().isoformat()
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS usage(day TEXT PRIMARY KEY, calls INTEGER)")
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT calls FROM usage WHERE day = ?", (today,)).fetchone()
            used = row[0] if row else 0
            if used + count > self.limit:
                raise ProviderError(
                    "local_quota_exceeded",
                    f"Local Gemini daily cap is {self.limit} requests; "
                    f"{used} reserved, {count} needed. Choose a local provider.",
                )
            db.execute(
                "INSERT INTO usage VALUES (?, ?) ON CONFLICT(day) "
                "DO UPDATE SET calls = excluded.calls",
                (today, used + count),
            )


class GeminiEngine:
    sample_rate = 24000

    def __init__(self, quota: DailyQuota, *, client=None):
        self.model = os.getenv("GEMINI_TTS_MODEL", GEMINI_MODEL)
        if self.model != GEMINI_MODEL:
            raise ProviderError(
                "unsupported_model",
                f"Use {GEMINI_MODEL} for Thai. Flash-Lite TTS does not list Thai "
                "as supported; no automatic model substitution is performed.",
            )
        if client is None:
            if not os.getenv("GEMINI_API_KEY"):
                raise ProviderError(
                    "missing_api_key", "Set GEMINI_API_KEY from a Free-tier project."
                )
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=os.environ["GEMINI_API_KEY"],
                vertexai=False,
                http_options=types.HttpOptions(
                    api_version="v1beta",
                    timeout=120000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        self.client, self.quota = client, quota

    def synthesize(self, text: str, voice: str) -> np.ndarray:
        from google.genai import types

        config = types.GenerateContentConfig(
            temperature=1,
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                )
            ),
        )
        payload = bytearray()
        mime_type = None
        try:
            for chunk in self.client.models.generate_content_stream(
                model=self.model,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=text)])],
                config=config,
            ):
                for part in chunk.parts or []:
                    inline = part.inline_data
                    if not inline or not inline.data:
                        continue
                    if mime_type is not None and inline.mime_type != mime_type:
                        raise ProviderError(
                            "invalid_audio", "Gemini changed audio format mid-stream."
                        )
                    mime_type = inline.mime_type
                    payload.extend(inline.data)
                    if len(payload) > self.sample_rate * 2 * 60:
                        raise ProviderError(
                            "invalid_audio", "Gemini utterance exceeded 60 seconds."
                        )
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 -- sanitize all SDK/transport exception messages
            # Do not echo SDK exception text, which may contain request data or credentials.
            code = getattr(exc, "code", None)
            if code == 429:
                raise ProviderError(
                    "quota_exceeded",
                    "Gemini quota/rate limit reached. "
                    "No retry or paid-model fallback was attempted.",
                ) from None
            if code in (401, 403):
                raise ProviderError(
                    "gemini_access_denied", "Check the Gemini API key/project access."
                ) from None
            raise ProviderError(
                "gemini_request_failed", f"Gemini request failed ({type(exc).__name__})."
            ) from None
        if not payload or not mime_type:
            raise ProviderError("no_audio", "Gemini returned no audio; check content/model access.")
        return decode_audio(bytes(payload), mime_type)


class ProviderPool:
    def __init__(self, output_dir: Path, *, offline: bool = False):
        self.output_dir, self.offline = output_dir, offline
        cache = Path(os.getenv("THAI_MCP_CACHE_DIR", str(output_dir.parent / ".cache"))).resolve()
        os.environ.setdefault("HF_HOME", str(cache / "huggingface"))
        os.environ.setdefault("PYTHAINLP_DATA", str(cache / "pythainlp"))
        os.environ.setdefault("NLTK_DATA", str(cache / "nltk"))
        if offline:
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["PYTHAINLP_OFFLINE"] = "1"
        self.lock = threading.Lock()
        self.engines = {}

    def engine(self, name: str):
        if self.offline and name == "gemini":
            raise ProviderError(
                "offline_provider", "Gemini needs network access. Choose wayu/vachana."
            )
        if not module_installed(CATALOG[name]["module"]):
            raise ProviderError(
                "missing_dependency",
                f"Install this provider: uv sync --locked --inexact --no-dev --extra {name}",
            )
        if name not in self.engines:
            if name == "wayu":
                engine = WayuEngine(self.offline)
            elif name == "vachana":
                engine = VachanaEngine(self.offline)
            else:
                limit = int(os.getenv("GEMINI_MAX_REQUESTS_PER_DAY", "50"))
                if limit < 1:
                    raise ProviderError(
                        "invalid_config", "GEMINI_MAX_REQUESTS_PER_DAY must be positive."
                    )
                engine = GeminiEngine(DailyQuota(self.output_dir / ".gemini-usage.sqlite3", limit))
            self.engines[name] = engine
        return self.engines[name]

    def render(self, request: DialogueRequest) -> RenderedAudio:
        # Third-party libraries sometimes print; never let them corrupt stdio JSON-RPC.
        with self.lock, contextlib.redirect_stdout(sys.stderr):
            engine = self.engine(request.provider)
            if request.provider == "gemini":
                engine.quota.reserve(len(request.turns))
            return render_dialogue(request, engine)

    def prepare(self, name: str) -> None:
        if name == "gemini":
            raise ProviderError("invalid_config", "Gemini has no local model to download.")
        with self.lock, contextlib.redirect_stdout(sys.stderr):
            engine = self.engine(name)
            if name == "vachana":
                for voice in CATALOG[name]["voices"]:
                    engine.load_voice(voice)
