from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from mcp.server.fastmcp import FastMCP
from mcp.types import AudioContent, CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from .audio import MODEL_ID, DialogueRequest, LazyEngine, Turn

INSTRUCTIONS = """Create Thai dialogues with synthesize_thai_dialogue.
You (dots/ChatGPT) write the script; no separate text-generation API is needed.
Write 4-8 short, natural alternating A/B turns in Thai, with optional Japanese translations.
Aim for 20 seconds unless the user specifies a length. Pass target_seconds (10-30).
The tool measures actual speech: on duration_out_of_range, rewrite the script using
suggested_text_ratio and retry at most twice. Never claim success when isError is true.
Return the Thai transcript, Japanese translations, measured duration and audio to the user.
The local MMS backend has ONE voice, regardless of speaker labels. It is CC-BY-NC-4.0.
AudioContent playback depends on the client. audio_path is on the SERVER filesystem;
do not present that path as a downloadable URL to a remote ChatGPT user.
"""


def text_result(data: dict, *, error: bool = False) -> CallToolResult:
    return CallToolResult(
        isError=error, content=[TextContent(type="text", text=json.dumps(data, ensure_ascii=False))]
    )


def create_server(
    *, renderer=None, output_dir: Path | None = None, host: str = "127.0.0.1", port: int = 3000
) -> FastMCP:
    mcp = FastMCP(
        "Thai Dialogue Audio",
        instructions=INSTRUCTIONS,
        host=host,
        port=port,
        stateless_http=True,
        json_response=True,
    )
    engine = renderer or LazyEngine(offline=os.getenv("THAI_MCP_OFFLINE") == "1")
    destination = output_dir or Path(os.getenv("THAI_MCP_OUTPUT_DIR", "output")).resolve()
    # One running generation; additional calls wait without blocking the event loop.
    generation_lock = asyncio.Lock()

    @mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
        )
    )
    async def synthesize_thai_dialogue(
        turns: Annotated[list[Turn], Field(min_length=2, max_length=12)],
        target_seconds: Annotated[float, Field(ge=10, le=30)] = 20,
        pause_ms: Annotated[int, Field(ge=100, le=600)] = 250,
    ) -> CallToolResult:
        """Synthesize a Thai A/B script locally into a 10-30 second WAV.

        Write the script yourself, using Thai script and number words. The backend
        uses one voice for both speakers. target_seconds is advisory; successful
        outputs always have an actual duration in [10, 30]. If too short/long,
        revise the script according to the error's suggested_text_ratio and retry.
        Returns inline WAV audio, a server-local WAV path and timestamped transcript.
        First use downloads the model; pre-download before connecting a remote agent.
        """
        request = DialogueRequest(turns=turns, target_seconds=target_seconds, pause_ms=pause_ms)
        async with generation_lock:
            try:
                result = await asyncio.to_thread(engine.render, request)
            except Exception as exc:
                # Keep diagnostic detail in stderr, away from the stdio protocol.
                import logging

                logging.getLogger(__name__).exception("Local speech synthesis failed")
                return text_result(
                    {
                        "error": "synthesis_failed",
                        "exception": type(exc).__name__,
                        "message": "Check model download/cache and server stderr.",
                    },
                    error=True,
                )
            duration = result.duration_seconds
            if not 10 <= duration <= 30:
                speech_duration = duration - (len(turns) - 1) * pause_ms / 1000
                desired_speech = target_seconds - (len(turns) - 1) * pause_ms / 1000
                return text_result(
                    {
                        "error": "duration_out_of_range",
                        "actual_seconds": duration,
                        "allowed_seconds": [10, 30],
                        "target_seconds": target_seconds,
                        "suggested_text_ratio": round(
                            desired_speech / max(speech_duration, 0.01), 2
                        ),
                        "message": "Rewrite the Thai script to the suggested length ratio, then retry.",
                    },
                    error=True,
                )
            identifier = uuid4().hex
            metadata = {
                "id": identifier,
                "duration_seconds": duration,
                "target_seconds": target_seconds,
                "mime_type": "audio/wav",
                "model": MODEL_ID,
                "voice_count": 1,
                "model_license": "CC-BY-NC-4.0",
                "ai_generated": True,
                "audio_path": str(destination / f"{identifier}.wav"),
                "turns": result.timeline,
            }
            destination.mkdir(parents=True, exist_ok=True)
            (destination / f"{identifier}.wav").write_bytes(result.wav)
            (destination / f"{identifier}.json").write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            response = text_result(metadata)
            response.content.append(
                AudioContent(
                    type="audio",
                    mimeType="audio/wav",
                    data=base64.b64encode(result.wav).decode("ascii"),
                )
            )
            return response

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Thai dialogue audio MCP")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--download-model", action="store_true")
    args = parser.parse_args()
    if args.download_model:
        from .audio import MMSEngine

        engine = MMSEngine()
        print(f"Ready: {MODEL_ID} ({engine.sample_rate} Hz)")
        return
    create_server(host=args.host, port=args.port).run(transport=args.transport)


if __name__ == "__main__":
    main()
