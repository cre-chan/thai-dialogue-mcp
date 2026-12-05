from __future__ import annotations

import io
import re
import wave
from dataclasses import dataclass
from typing import Annotated, Literal, Protocol

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .catalog import Provider, resolve_voices


class Turn(BaseModel):
    """1発話分の台本。日本語訳は表示用で、音声合成には渡しません。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    speaker: Annotated[
        Literal["A", "B"], Field(description="話者の識別子。A/Bを交互に指定します。")
    ]
    text: Annotated[
        str,
        Field(
            min_length=1,
            max_length=300,
            description="読み上げるタイ文字の本文（1〜300文字）。数字はタイ語の読み方で指定します。",
        ),
    ]
    translation_ja: Annotated[
        str,
        Field(max_length=600, description="表示用の日本語訳（600文字まで）。省略時は空文字です。"),
    ] = ""

    @field_validator("text")
    @classmethod
    def thai_text(cls, value: str) -> str:
        if not re.search(r"[ก-๛]", value):
            raise ValueError("Each turn must contain Thai script, not romanized Thai.")
        if re.search(r"[^\u0e00-\u0e7f\s.,!?…\-–—'\"()ๆ]", value):
            raise ValueError("Use Thai letters/Thai number words and punctuation only.")
        return value


class DialogueRequest(BaseModel):
    """タイ語会話の音声生成に必要な台本・目標秒数・方式・声の設定。"""

    model_config = ConfigDict(extra="forbid")
    turns: Annotated[
        list[Turn],
        Field(
            min_length=2,
            max_length=12,
            description="読み上げ順のA/B交互の台本（2〜12発話、本文合計1200文字まで）。",
        ),
    ]
    target_seconds: Annotated[
        float,
        Field(
            ge=10,
            le=30,
            description="目標の音声長（秒）。既定20秒、10〜30秒。実測値が目標と一致する保証はありません。",
        ),
    ] = 20
    pause_ms: Annotated[
        int,
        Field(
            ge=100,
            le=600,
            description="発話と発話の間に挿入する無音（ミリ秒）。既定250、100〜600。先頭・末尾には追加しません。",
        ),
    ] = 250
    provider: Annotated[
        Provider,
        Field(
            description="音声合成方式。wayu/vachanaはローカル、geminiはGoogle API。リクエストモデルの既定はwayuで、MCP呼び出し時に省略するとサーバーの設定値を使います。"
        ),
    ] = "wayu"
    voice_a: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=80,
            pattern=r"^[A-Za-z0-9_-]+$",
            description="話者Aのプリセット音声名。省略（None）時は選択した方式のA用既定音声を使います。",
        ),
    ] = None
    voice_b: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=80,
            pattern=r"^[A-Za-z0-9_-]+$",
            description="話者Bのプリセット音声名。省略（None）時は選択した方式のB用既定音声を使います。",
        ),
    ] = None

    @model_validator(mode="after")
    def alternating(self) -> DialogueRequest:
        if any(a.speaker == b.speaker for a, b in zip(self.turns, self.turns[1:])):
            raise ValueError("Alternate speakers A and B.")
        if sum(len(t.text) for t in self.turns) > 1200:
            raise ValueError("Total Thai text must be at most 1200 characters.")
        resolve_voices(self.provider, self.voice_a, self.voice_b)
        return self

    @property
    def voices(self) -> dict[str, str]:
        return resolve_voices(self.provider, self.voice_a, self.voice_b)


class SpeechEngine(Protocol):
    sample_rate: int

    def synthesize(self, text: str, voice: str) -> np.ndarray: ...


@dataclass
class RenderedAudio:
    wav: bytes
    duration_seconds: float
    timeline: list[dict]


def render_dialogue(request: DialogueRequest, engine: SpeechEngine) -> RenderedAudio:
    segments: list[np.ndarray] = []
    timeline = []
    frames = 0
    silence = np.zeros(round(engine.sample_rate * request.pause_ms / 1000), dtype=np.float32)
    voices = request.voices
    for index, turn in enumerate(request.turns):
        if index:
            segments.append(silence)
            frames += len(silence)
        segment = np.asarray(engine.synthesize(turn.text, voices[turn.speaker]), dtype=np.float32)
        if segment.ndim != 1 or not len(segment) or not np.isfinite(segment).all():
            raise ValueError("Speech model returned invalid audio.")
        if np.max(np.abs(segment)) < 1e-6:
            raise ValueError("Speech model returned silent audio.")
        start = frames / engine.sample_rate
        frames += len(segment)
        segments.append(segment)
        timeline.append(
            {
                **turn.model_dump(),
                "voice": voices[turn.speaker],
                "start_seconds": start,
                "end_seconds": frames / engine.sample_rate,
            }
        )
    pcm = (np.clip(np.concatenate(segments), -1, 1) * 32767).astype("<i2").tobytes()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(engine.sample_rate)
        wav.writeframes(pcm)
    return RenderedAudio(buffer.getvalue(), frames / engine.sample_rate, timeline)
