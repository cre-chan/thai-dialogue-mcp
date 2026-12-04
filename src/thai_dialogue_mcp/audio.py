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
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    speaker: Literal["A", "B"]
    text: Annotated[str, Field(min_length=1, max_length=300)]
    translation_ja: Annotated[str, Field(max_length=600)] = ""

    @field_validator("text")
    @classmethod
    def thai_text(cls, value: str) -> str:
        if not re.search(r"[ก-๛]", value):
            raise ValueError("Each turn must contain Thai script, not romanized Thai.")
        if re.search(r"[^\u0e00-\u0e7f\s.,!?…\-–—'\"()ๆ]", value):
            raise ValueError("Use Thai letters/Thai number words and punctuation only.")
        return value


class DialogueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turns: Annotated[list[Turn], Field(min_length=2, max_length=12)]
    target_seconds: Annotated[float, Field(ge=10, le=30)] = 20
    pause_ms: Annotated[int, Field(ge=100, le=600)] = 250
    provider: Provider = "wayu"
    voice_a: Annotated[
        str | None, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    ] = None
    voice_b: Annotated[
        str | None, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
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
