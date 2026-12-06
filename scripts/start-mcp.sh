#!/bin/sh
set -eu

THAI_MCP_REPO=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
export THAI_MCP_OUTPUT_DIR="$THAI_MCP_REPO/output"
export THAI_MCP_CACHE_DIR="$THAI_MCP_REPO/.cache"
cd "$THAI_MCP_REPO"

# 既定方式を変える場合は、--provider wayuを--provider vachanaまたは--provider geminiに変更します。
exec "$THAI_MCP_REPO/.venv/bin/thai-dialogue-mcp" --provider wayu "$@"
