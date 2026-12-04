from __future__ import annotations

import io
import re
import threading
import wave
from dataclasses import dataclass
from typing import Annotated, Literal, Protocol

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MODEL_ID = "facebook/mms-tts-tha"
# Pin the model as well as Python dependencies for reproducible downloads.
MODEL_REVISION = "fcecc37a91566f4a36ba6c6c8aa39830ff6daa9d"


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

    @model_validator(mode="after")
    def alternating(self) -> DialogueRequest:
        if any(a.speaker == b.speaker for a, b in zip(self.turns, self.turns[1:])):
            raise ValueError("Alternate speakers A and B.")
        if sum(len(t.text) for t in self.turns) > 1200:
            raise ValueError("Total Thai text must be at most 1200 characters.")
        return self


class SpeechEngine(Protocol):
    sample_rate: int

    def synthesize(self, text: str) -> np.ndarray: ...


class MMSEngine:
    """One local voice; speaker labels do not represent different voice identities."""

    def __init__(self, offline: bool = False):
        import torch
        from transformers import AutoTokenizer, VitsModel

        self.torch = torch
        torch.set_num_threads(min(torch.get_num_threads(), 4))
        options = {"revision": MODEL_REVISION, "local_files_only": offline}
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, **options)
        self.model = VitsModel.from_pretrained(MODEL_ID, use_safetensors=True, **options)
        self.model.eval()
        self.sample_rate = self.model.config.sampling_rate

    def synthesize(self, text: str) -> np.ndarray:
        inputs = self.tokenizer(text, return_tensors="pt")
        if inputs["input_ids"].numel() < 2:
            raise ValueError("The speech tokenizer could not read this Thai text.")
        with self.torch.inference_mode(), self.torch.random.fork_rng():
            self.torch.manual_seed(42)
            return self.model(**inputs).waveform[0].cpu().numpy().copy()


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
    for index, turn in enumerate(request.turns):
        if index:
            segments.append(silence)
            frames += len(silence)
        segment = np.asarray(engine.synthesize(turn.text), dtype=np.float32)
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


class LazyEngine:
    """Serialize model use; keep MCP startup fast and avoid concurrent CPU inference."""

    def __init__(self, offline: bool = False):
        self.offline = offline
        self.lock = threading.Lock()
        self.engine: MMSEngine | None = None

    def render(self, request: DialogueRequest) -> RenderedAudio:
        with self.lock:
            if self.engine is None:
                self.engine = MMSEngine(offline=self.offline)
            return render_dialogue(request, self.engine)
