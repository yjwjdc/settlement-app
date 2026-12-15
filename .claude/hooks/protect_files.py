#!/usr/bin/env python3
"""Block writes to secrets, VCS internals, dependencies, and Claude config."""
import json
import os
import sys
from pathlib import Path

try:
    payload = json.load(sys.stdin)
except Exception:
    # Fail closed: malformed hook input should not silently permit a write.
    print("Hook input을 읽지 못해 파일 변경을 차단했습니다.", file=sys.stderr)
    sys.exit(2)

tool_input = payload.get("tool_input") or {}
raw_path = tool_input.get("file_path") or tool_input.get("path") or ""
if not raw_path:
    # Unknown path: do not impose a blanket block on unrelated tool payloads.
    sys.exit(0)

path = Path(raw_path).expanduser()
try:
    resolved = path.resolve(strict=False)
except Exception:
    resolved = path

parts = {part.lower() for part in resolved.parts}
name = resolved.name.lower()

blocked_names = {".env"}
blocked_dirs = {".git", ".claude", "node_modules", ".venv", "venv", "__pycache__"}

is_env_secret = name.startswith(".env.") and name != ".env.example"
is_blocked = name in blocked_names or is_env_secret or any(p in blocked_dirs for p in parts)

if is_blocked:
    print(
        json.dumps(
            {
                "decision": "block",
                "reason": f"보호 경로는 수정할 수 없습니다: {raw_path}",
            },
            ensure_ascii=False,
        )
    )
    sys.exit(2)

sys.exit(0)
