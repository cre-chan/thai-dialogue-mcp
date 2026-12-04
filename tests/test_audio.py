import asyncio
import base64
import io
import json
import wave

import numpy as np
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import ValidationError

from thai_dialogue_mcp.audio import DialogueRequest, Turn, render_dialogue
from thai_dialogue_mcp.server import create_server


def turns():
    return [Turn(speaker="A", text="สวัสดีค่ะ"), Turn(speaker="B", text="สวัสดีครับ")]


class FakeEngine:
    sample_rate = 16000

    def __init__(self, seconds):
        self.seconds = seconds

    def synthesize(self, text):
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
            assert tools.tools[0].name == "synthesize_thai_dialogue"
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
                wav = base64.b64decode(result.content[1].data)
                assert wav == next(tmp_path.glob("*.wav")).read_bytes()
                assert metadata["voice_count"] == 1
                assert 10 <= metadata["duration_seconds"] <= 30
                assert json.loads(next(tmp_path.glob("*.json")).read_text()) == metadata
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
