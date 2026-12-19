"""Build the same stdio command for the tunnel profile and its standalone probe."""

from pathlib import Path


def stdio_command(project: Path, provider: str | None) -> list[str]:
    provider = provider or "wayu"
    command = [
        "/bin/sh",
        str(project / "scripts/start-mcp.sh"),
        "--transport",
        "stdio",
        "--provider",
        provider,
    ]
    if provider in ("wayu", "vachana"):
        command.append("--offline")
    return command
