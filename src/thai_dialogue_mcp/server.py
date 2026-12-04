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

from .audio import DialogueRequest, Turn
from .catalog import CATALOG, Provider
from .providers import ProviderError, ProviderPool, module_installed

INSTRUCTIONS = """Create Thai dialogues with synthesize_thai_dialogue.
You (dots/ChatGPT) write the script; no separate text-generation API is needed.
Write 4-8 short, natural alternating A/B turns in Thai, with optional Japanese translations.
Aim for 20 seconds unless the user specifies a length. Pass target_seconds (10-30).
The tool measures actual speech: on duration_out_of_range, rewrite the script using
suggested_text_ratio and retry at most twice. Never claim success when isError is true.
Return the Thai transcript, Japanese translations, measured duration and audio to the user.
Call list_tts_providers to discover three options: wayu (12 local voices), vachana
(4 local voices), gemini (Google API, requires a Free-tier project key).
Use the user's chosen provider; otherwise use the server default (wayu by default).
No reference audio is needed. Each speaker has its own configurable preset voice.
Gemini sends Thai utterances to Google. Never switch a local request to Gemini yourself.
Use gemini-3.8-flash-tts for Thai; Flash-Lite TTS does not list Thai as supported.
On quota/access errors, report the error; do not retry or switch providers automatically.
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
    destination = output_dir or Path(os.getenv("THAI_MCP_OUTPUT_DIR", "output")).resolve()
    engine = renderer or ProviderPool(destination, offline=os.getenv("THAI_MCP_OFFLINE") == "1")
    default_provider = os.getenv("THAI_MCP_PROVIDER", "wayu")
    if default_provider not in CATALOG:
        raise ValueError("THAI_MCP_PROVIDER must be wayu, vachana or gemini.")
    # One running generation; additional calls wait without blocking the event loop.
    generation_lock = asyncio.Lock()

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def list_tts_providers() -> dict:
        """List the three TTS options and their voices/setup, without loading models or calling APIs."""
        return {
            "default_provider": default_provider,
            "providers": [
                {
                    "provider": name,
                    "model": entry["model"],
                    "local": entry["local"],
                    "model_license": entry["license"],
                    "voices": entry["voices"],
                    "default_voices": dict(zip(("A", "B"), entry["defaults"])),
                    "dependency_installed": module_installed(entry["module"]),
                    "api_key_configured": bool(os.getenv("GEMINI_API_KEY"))
                    if name == "gemini"
                    else None,
                    "requires_reference_audio": False,
                }
                for name, entry in CATALOG.items()
            ],
            "gemini_note": "Uses gemini-3.8-flash-tts (Thai supported), not Flash-Lite TTS. "
            "Use a Google Free-tier project. The server cannot verify billing tier. "
            "One API request per turn; no automatic retry/fallback.",
        }

    @mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
        )
    )
    async def synthesize_thai_dialogue(
        turns: Annotated[list[Turn], Field(min_length=2, max_length=12)],
        target_seconds: Annotated[float, Field(ge=10, le=30)] = 20,
        pause_ms: Annotated[int, Field(ge=100, le=600)] = 250,
        provider: Provider | None = None,
        voice_a: Annotated[
            str | None, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
        ] = None,
        voice_b: Annotated[
            str | None, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
        ] = None,
    ) -> CallToolResult:
        """Synthesize a Thai A/B script into a 10-30 second WAV with two preset voices.

        Write the script yourself, using Thai script and number words.
        Choose wayu/vachana for local synthesis, or gemini to send text to Google.
        No reference audio needed. Discover preset voices with list_tts_providers.
        target_seconds is advisory; successful
        outputs always have an actual duration in [10, 30]. If too short/long,
        revise the script according to the error's suggested_text_ratio and retry.
        Returns inline WAV audio, a server-local WAV path and timestamped transcript.
        First use downloads the model; pre-download before connecting a remote agent.
        """
        request = DialogueRequest(
            turns=turns,
            target_seconds=target_seconds,
            pause_ms=pause_ms,
            provider=provider or default_provider,
            voice_a=voice_a,
            voice_b=voice_b,
        )
        async with generation_lock:
            try:
                result = await asyncio.to_thread(engine.render, request)
            except ProviderError as exc:
                return text_result(
                    {"error": exc.code, "provider": request.provider, "message": str(exc)},
                    error=True,
                )
            except Exception as exc:  # noqa: BLE001 -- isolate optional speech-library failures
                return text_result(
                    {
                        "error": "synthesis_failed",
                        "provider": request.provider,
                        "exception": type(exc).__name__,
                        "message": "Check provider dependencies and model cache. "
                        "Pre-download local models with --download-model --provider NAME.",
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
                "provider": request.provider,
                "model": CATALOG[request.provider]["model"],
                "voice_count": len(set(request.voices.values())),
                "voices": request.voices,
                "local": CATALOG[request.provider]["local"],
                "model_license": CATALOG[request.provider]["license"],
                "api_requests": len(turns) if request.provider == "gemini" else 0,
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
    parser = argparse.ArgumentParser(description="Thai dialogue audio MCP (Wayu/Vachana/Gemini)")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--download-model", action="store_true")
    parser.add_argument(
        "--provider",
        choices=list(CATALOG),
        help="Default provider (otherwise THAI_MCP_PROVIDER or wayu)",
    )
    args = parser.parse_args()
    if args.provider:
        os.environ["THAI_MCP_PROVIDER"] = args.provider
    if args.download_model:
        name = os.getenv("THAI_MCP_PROVIDER", "wayu")
        pool = ProviderPool(
            Path(os.getenv("THAI_MCP_OUTPUT_DIR", "output")).resolve(),
            offline=os.getenv("THAI_MCP_OFFLINE") == "1",
        )
        pool.prepare(name)
        print(f"Ready: {name}")
        return
    create_server(host=args.host, port=args.port).run(transport=args.transport)


if __name__ == "__main__":
    main()
