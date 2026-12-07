"""Allowlisted diagnostics: never emit exception text, response bodies, URLs or CLI output."""

from __future__ import annotations

import re


def exception_details(error: BaseException, stage: str) -> dict:
    result = {"error": "operation_failed", "stage": stage}
    pending = [error]
    visited = set()
    while pending and len(visited) < 40:
        item = pending.pop()
        if id(item) in visited:
            continue
        visited.add(id(item))
        response = getattr(item, "response", None)
        status = getattr(response, "status_code", None)
        if isinstance(status, int) and 100 <= status <= 599:
            # Preserve the first HTTP failure; 429 must never trigger an automatic retry.
            if "http_status" not in result:
                result.update(error="http_error", http_status=status)
                headers = getattr(response, "headers", {})
                retry = headers.get("retry-after", headers.get("Retry-After", ""))
                if re.fullmatch(r"\d{1,5}", str(retry)) and int(retry) <= 86400:
                    result["retry_after_seconds"] = int(retry)
        elif isinstance(item, TimeoutError) and "http_status" not in result:
            result["error"] = "timeout"
        elif (
            isinstance(item, (ConnectionError, OSError))
            and "http_status" not in result
            or (
                type(item).__name__ in {"ConnectError", "ConnectTimeout", "ReadTimeout"}
                and "http_status" not in result
            )
        ):
            result["error"] = "connection_failed"
        pending.extend(
            child for child in getattr(item, "exceptions", ()) if isinstance(child, BaseException)
        )
        pending.extend(
            child
            for child in (item.__cause__, item.__context__)
            if isinstance(child, BaseException)
        )
    return result


def process_details(returncode: int, stdout: str, stderr: str) -> dict:
    diagnostic = (stdout + "\n" + stderr).lower()
    reason = "cli_failed"
    for phrase, known_reason in (
        ("unknown flag", "unsupported_option"),
        ("unrecognized arguments", "unsupported_option"),
        ("permission denied", "permission_denied"),
        ("already exists", "profile_exists"),
        ("unauthorized", "authentication_failed"),
        ("invalid config", "invalid_configuration"),
    ):
        if phrase in diagnostic:
            reason = known_reason
            break
    return {"error": reason, "stage": "tunnel_init", "exit_code": returncode}
