from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import AudioContent, CallToolResult, TextContent, ToolAnnotations
from pydantic import Field, StrictBool, ValidationError

from . import PROBING, ROOT, STARTED, installation_id, installation_lock
from .audio import DialogueRequest, Turn
from .catalog import CATALOG, Provider
from .providers import ProviderError, ProviderPool, module_installed
from .updater import Updater, safe_call

INSTRUCTIONS = """Create Thai dialogues with synthesize_thai_dialogue.
You (dots/ChatGPT) write the script; no separate text-generation API is needed.
Write 4-8 short, natural alternating A/B turns in Thai, with optional Japanese translations.
Aim for 20 seconds unless the user specifies a length. Pass target_seconds (10-30).
The tool measures actual speech: on duration_out_of_range, rewrite the script using
suggested_text_ratio and retry at most twice. Never claim success when isError is true.
Present the AI-generated audio and measured duration. For listening exercises, ask questions
without revealing the script, translation or answers until the learner responds. Use your
original script for feedback. Never paste audio data or tool inputs into the conversation.
The server returns before the listener presses Play. Use the client's or listener's
feedback to confirm playback of this clip. If no player appears, report that separately
and offer a compatible ChatGPT client or a text exercise with permission.
Call list_tts_providers to discover three options: wayu (12 local voices), vachana
(4 local voices), gemini (Google API, requires a Free-tier project key).
Use the user's chosen provider; otherwise use the server default (wayu by default).
No reference audio is needed. Each speaker has its own configurable preset voice.
Gemini sends Thai utterances to Google. Never switch a local request to Gemini yourself.
Use gemini-3.8-flash-tts for Thai; Flash-Lite TTS does not list Thai as supported.
On quota/access errors, report the error; do not retry or switch providers automatically.
Only save files when explicitly requested. audio_path is on the SERVER filesystem;
do not present that path as a downloadable URL to a remote ChatGPT user.
"""


def text_result(data: dict, *, error: bool = False) -> CallToolResult:
    return CallToolResult(
        isError=error, content=[TextContent(type="text", text=json.dumps(data, ensure_ascii=False))]
    )


PLAYER_URI = "ui://thai-dialogue/player-v1.5.html"
PREVIOUS_PLAYER_URIS = (
    "ui://thai-dialogue/player-v1.4.html",
    "ui://thai-dialogue/player-v1.3.html",
    "ui://thai-dialogue/player-v1.2.html",
    "ui://thai-dialogue/player-v1.1.html",
    "ui://thai-dialogue/player-v1.html",
)
# Parts share one response. Splitting bounds individual strings, not total bytes.
BASE64_PART_SIZE = 8192
# 720,000 bytes expand to 960,000 Base64 characters, leaving room for JSON
# in a 1 MiB Codex event. This triggers compression, not a universal file limit.
INLINE_WAV_LIMIT = 720_000


def player_payload(wav: bytes) -> tuple[str, bytes]:
    """Losslessly shrink large PCM WAVs in memory, using Wayu's existing dependency."""
    if len(wav) <= INLINE_WAV_LIMIT:
        return "wav", wav
    try:
        import soundfile as sf

        samples, rate = sf.read(io.BytesIO(wav), dtype="int16")
        with io.BytesIO() as out:
            sf.write(out, samples, rate, format="FLAC", subtype="PCM_16")
            compressed = out.getvalue()
    except (ImportError, OSError, RuntimeError, ValueError):
        # Providers without libsndfile can still use the original WAV.
        return "wav", wav
    return ("flac", compressed) if len(compressed) < len(wav) else ("wav", wav)


class DialogueServer(FastMCP):
    async def call_tool(self, name, arguments):
        allowed = {
            "check_for_updates": {"skill_revision"},
            "update_mcp": {
                "approved_version", "approved_commit", "confirmed", "prepared_skill_revision"
            },
        }
        if name in allowed and set(arguments or {}) - allowed[name]:
            return text_result({"error": "invalid_request"}, error=True)
        # FastMCP can include the entire input script in a validation error.
        try:
            return await super().call_tool(name, arguments)
        except ToolError as exc:
            if not isinstance(exc.__cause__, ValidationError):
                raise
            errors = exc.__cause__.errors(include_input=False, include_context=False)
            return text_result(
                {"error": "invalid_request", "fields": [e["loc"] for e in errors]}, error=True
            )


def register_updates(mcp, generation_lock, provider):
    updater = Updater(ROOT, provider)
    if not PROBING and STARTED is not None:
        with installation_lock(ROOT, exclusive=False):
            if STARTED != installation_id() or updater.pending.exists():
                raise RuntimeError("Installation changed during startup. Try again.")

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    async def check_for_updates(skill_revision: str) -> dict:
        """Check the official stable release using the SKILL's mcp-commit.txt. No files written."""
        return await asyncio.to_thread(safe_call, updater.check, skill_revision)

    @mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True
        )
    )
    async def update_mcp(
        approved_version: str,
        approved_commit: str,
        confirmed: StrictBool,
        prepared_skill_revision: str | None = None,
    ) -> dict:
        """Overwrite this installation only after explicit user approval of the exact offer.

        For a joint update, first verify the SKILL ZIP and permissions on the client.
        Pass its mcp-commit.txt as prepared_skill_revision. Never infer consent.
        """
        if generation_lock.locked():
            return {"status": "held", "reason": "busy"}
        async with generation_lock:
            return await asyncio.to_thread(
                safe_call, updater.apply, approved_version, approved_commit, confirmed,
                prepared_skill_revision,
            )


def create_server(
    *,
    renderer=None,
    output_dir: Path | None = None,
    default_provider: Provider = "wayu",
    offline: bool = False,
    host: str = "127.0.0.1",
    port: int = 3000,
    enable_updates: bool = False,
) -> FastMCP:
    mcp = DialogueServer(
        "Thai Dialogue Audio",
        instructions=INSTRUCTIONS,
        host=host,
        port=port,
        stateless_http=True,
        json_response=True,
    )
    destination = output_dir or Path(os.getenv("THAI_MCP_OUTPUT_DIR", "output")).resolve()
    engine = renderer or ProviderPool(destination, offline=offline)
    # One running generation; additional calls wait without blocking the event loop.
    generation_lock = asyncio.Lock()

    def audio_player() -> str:
        """Inline Thai listening player with no external assets."""
        return files("thai_dialogue_mcp").joinpath("player.html").read_text(encoding="utf-8")

    # Older conversations may still reference the previous template.
    for uri in (PLAYER_URI, *PREVIOUS_PLAYER_URIS):
        mcp.resource(
            uri,
            mime_type="text/html;profile=mcp-app",
            meta={"ui": {"csp": {"connectDomains": [], "resourceDomains": []}}},
        )(audio_player)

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
        meta={"ui": {"resourceUri": PLAYER_URI}, "openai/outputTemplate": PLAYER_URI},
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
        save_files: Annotated[
            StrictBool, Field(description="Save WAV and transcript JSON only on explicit request.")
        ] = False,
        audio_delivery: Annotated[
            Literal["meta", "audio_content"],
            Field(description="Default: meta for the card. Select audio_content for native WAV."),
        ] = "meta",
    ) -> CallToolResult:
        """Synthesize a Thai A/B script into a 10-30 second WAV with two preset voices.

        Write the script yourself, using Thai script and number words.
        Choose wayu/vachana for local synthesis, or gemini to send text to Google.
        No reference audio needed. Discover preset voices with list_tts_providers.
        target_seconds is advisory; successful
        outputs always have an actual duration in [10, 30]. If too short/long,
        revise the script according to the error's suggested_text_ratio and retry.
        By default the card reads audio from _meta.audioBase64Parts. Only request
        audio_delivery="audio_content" to return one native WAV block instead.
        Never retry through another delivery mode automatically.
        playback="unconfirmed" means the server cannot observe this clip being played.
        Keep the original script for grading. Do not reveal it before the learner answers.
        Leave save_files false unless the user asks to save both WAV and transcript JSON.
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
            def render():
                with installation_lock(ROOT, exclusive=False):
                    return engine.render(request)

            try:
                result = await asyncio.to_thread(render)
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
                # Per-call state at synthesis time. Client compatibility is tested separately.
                "playback": "unconfirmed",
                "audio_delivery": audio_delivery,
                "audio_bytes": len(result.wav),
                "wav_sha256": hashlib.sha256(result.wav).hexdigest()[:16],
                "saved": False,
            }
            if save_files:
                wav_path = destination / f"{identifier}.wav"
                json_path = wav_path.with_suffix(".json")
                saved = {**metadata, "saved": True, "audio_path": str(wav_path)}
                try:
                    destination.mkdir(parents=True, exist_ok=True)
                    wav_path.write_bytes(result.wav)
                    json_path.write_text(
                        json.dumps({**saved, "turns": result.timeline}, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                except OSError:
                    # The audio is still usable. Do not trigger a second paid synthesis.
                    metadata["save_error"] = "write_failed"
                    for path in (wav_path, json_path):
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            metadata["save_error"] = "cleanup_failed"
                else:
                    metadata = saved

            wire_format, payload = (
                player_payload(result.wav) if audio_delivery == "meta" else ("wav", result.wav)
            )
            metadata.update(wire_format=wire_format, wire_bytes=len(payload))
            response = text_result(metadata)
            encoded = base64.b64encode(payload).decode("ascii")
            # ChatGPT maps structuredContent to toolOutput. Never put the WAV or script there.
            response.structuredContent = {
                key: metadata[key]
                for key in (
                    "duration_seconds", "audio_bytes", "audio_delivery", "wav_sha256", "saved",
                    "wire_format", "wire_bytes",
                )
            }
            if audio_delivery == "meta":
                wire_hash = hashlib.sha256(payload).hexdigest()[:16]
                if wire_format == "flac":
                    # Cached v1.3 players validate the received bytes against these
                    # two legacy fields in either bridge. Keep the source WAV
                    # properties separate, including in the original text report.
                    response.structuredContent.update(
                        original_wav_bytes=metadata["audio_bytes"],
                        original_wav_sha256=metadata["wav_sha256"],
                        audio_bytes=len(payload),
                        wav_sha256=wire_hash,
                    )
                # FastMCP serializes response.meta as _meta. The host forwards it to the
                # card, which joins the parts in order and decodes them using Web Audio.
                # No second audio block, follow-up request or retrieval cache.
                response.meta = {
                    **response.structuredContent,
                    "wire_sha256": wire_hash,
                    "audioBase64Parts": [
                        encoded[i : i + BASE64_PART_SIZE]
                        for i in range(0, len(encoded), BASE64_PART_SIZE)
                    ]
                }
            else:
                response.content.append(AudioContent(type="audio", mimeType="audio/wav", data=encoded))
            return response

    if enable_updates:
        register_updates(mcp, generation_lock, default_provider)
    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Thai dialogue audio MCP (Wayu/Vachana/Gemini)")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--download-model", action="store_true")
    parser.add_argument("--offline", action="store_true", help="Use cached local models only")
    parser.add_argument(
        "--provider",
        choices=list(CATALOG),
        default="wayu",
        help="Default provider (default: wayu)",
    )
    args = parser.parse_args()
    if args.download_model:
        pool = ProviderPool(
            Path(os.getenv("THAI_MCP_OUTPUT_DIR", "output")).resolve(),
            offline=args.offline,
        )
        pool.prepare(args.provider)
        print(f"Ready: {args.provider}")
        return
    create_server(
        default_provider=args.provider,
        offline=args.offline,
        host=args.host,
        port=args.port,
        enable_updates=args.transport == "stdio",
    ).run(transport=args.transport)


if __name__ == "__main__":
    main()
