#!/usr/bin/env python3
"""Claude Code hook event logger for the local Agent Monitor.

Claude Code sends hook context as JSON on stdin. This script stores only
metadata needed by the dashboard; prompts/tool inputs/responses are not logged.
It is intentionally fail-open: errors never block Claude Code.
"""
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG = Path(os.environ.get("CLAUDE_MONITOR_LOG", str(HERE / "events.jsonl")))

EVENT_MAP = {
    "UserPromptSubmit": "userPromptSubmit",
    "PreToolUse": "preToolUse",
    "PostToolUse": "postToolUse",
    "Stop": "stop",
    "SubagentStart": "agentSpawn",
    "SubagentStop": "subagentStop",
    "SessionEnd": "sessionEnd",
}

def one_line(value, limit=120):
    return " ".join(str(value or "").split())[:limit]

def main():
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}

    hook_event = data.get("hook_event_name") or ""
    event = EVENT_MAP.get(hook_event)
    if not event:
        return

    # agent_id is present for subagent hooks/tool calls. The parent session
    # itself has no agent_id and is displayed as "orchestrator".
    agent_id = data.get("agent_id")
    agent_type = data.get("agent_type")
    if hook_event in ("SubagentStart", "SubagentStop") and not agent_type:
        return
    if agent_id:
        agent = one_line(agent_type or agent_id, 40)
    else:
        agent = "orchestrator"

    rec = {
        "ts": round(time.time(), 3),
        "agent": agent,
        "event": event,
        "sid": one_line(data.get("session_id"), 80),
        "agent_id": one_line(agent_id, 80) if agent_id else None,
        "agent_type": one_line(agent_type, 60) if agent_type else None,
    }

    tool = data.get("tool_name")
    if tool:
        rec["tool"] = one_line(tool, 60)

    # Keep only short, non-sensitive descriptions. Never persist tool_input,
    # tool_response, transcript content, or the full prompt.
    if hook_event == "UserPromptSubmit":
        rec["task"] = one_line(data.get("prompt"), 120)
    elif hook_event == "SubagentStart":
        rec["task"] = one_line(data.get("agent_type") or "Subagent", 120)
    elif hook_event == "PreToolUse":
        tool_input = data.get("tool_input")
        if isinstance(tool_input, dict):
            description = tool_input.get("description")
            if description:
                rec["purpose"] = one_line(description, 100)

    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8")
        fd = os.open(str(LOG), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except Exception:
        # Monitoring must never interfere with the user's Claude Code session.
        pass

if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
