#!/usr/bin/env python3
"""Read-only local dashboard backend for Claude Code agent hook events."""
import json
import os
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
LOG = Path(os.environ.get("CLAUDE_MONITOR_LOG", str(HERE / "events.jsonl")))
HOST = "127.0.0.1"
PORT = int(os.environ.get("CLAUDE_MONITOR_PORT", "8765"))
STALL_SEC = int(os.environ.get("CLAUDE_MONITOR_STALL_SEC", "900"))
RECENT_SEC = 600
WINDOW_SEC = 24 * 3600
MAX_READ = 5 * 1024 * 1024
MAX_CONSOLE = 80
MAIN_AGENT = "orchestrator"

ST_WORKING, ST_STALLED, ST_ABORTED, ST_DONE, ST_IDLE = (
    "작업중", "멈춤의심", "중단됨", "완료", "대기중"
)

def load_events():
    try:
        size = LOG.stat().st_size
        with LOG.open("rb") as f:
            if size > MAX_READ:
                f.seek(size - MAX_READ)
                f.readline()
            raw = f.read().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return []
    events = []
    for line in raw.splitlines():
        try:
            item = json.loads(line)
            if isinstance(item, dict) and isinstance(item.get("ts"), (int, float)):
                events.append(item)
        except Exception:
            continue
    return events

def clock(ts):
    return time.strftime("%H:%M:%S", time.localtime(ts))

def build_state(now=None):
    now = now or time.time()
    events = [e for e in load_events() if now - e["ts"] <= WINDOW_SEC]
    runs = []
    console = []
    open_by_key = {}
    latest_session_event = {}

    def run_key(agent, sid, agent_id):
        # agent_id differentiates multiple agents that share an agent_type.
        return (agent, sid or "unknown", agent_id or "")

    def find_open(agent, sid, agent_id):
        return open_by_key.get(run_key(agent, sid, agent_id))

    for e in events:
        agent = str(e.get("agent") or "unknown")
        ev = str(e.get("event") or "")
        sid = e.get("sid") or "unknown"
        aid = e.get("agent_id") or ""
        ts = e["ts"]
        key = run_key(agent, sid, aid)

        if ev == "userPromptSubmit":
            # A new prompt starts a new parent turn. If the previous turn never
            # emitted Stop, close it as interrupted before opening the next.
            old = find_open(agent, sid, aid)
            if old is not None:
                old["end"] = old["last"]
                old["aborted"] = True
            run = {
                "agent": agent, "sid": sid, "agent_id": aid, "task": e.get("task", ""),
                "start": ts, "last": ts, "end": None, "open_tools": 0,
                "aborted": False, "stage": None,
            }
            runs.append(run)
            open_by_key[key] = run
            console.append((ts, agent, "작업 시작: " + str(run["task"])[:60]))

        elif ev == "agentSpawn":
            run = {
                "agent": agent, "sid": sid, "agent_id": aid, "task": e.get("task", "Subagent"),
                "start": ts, "last": ts, "end": None, "open_tools": 0,
                "aborted": False, "stage": None,
            }
            runs.append(run)
            open_by_key[key] = run
            console.append((ts, agent, "하위 에이전트 시작"))

        elif ev == "preToolUse":
            run = find_open(agent, sid, aid)
            if run:
                run["last"] = ts
                run["open_tools"] += 1
            tool = e.get("tool", "tool")
            purpose = e.get("purpose")
            console.append((ts, agent, "도구 실행: " + str(tool) + ((" - " + purpose) if purpose else "")))

        elif ev == "postToolUse":
            run = find_open(agent, sid, aid)
            if run:
                run["last"] = ts
                run["open_tools"] = max(0, run["open_tools"] - 1)
            console.append((ts, agent, "도구 완료: " + str(e.get("tool", "tool"))))

        elif ev in ("stop", "subagentStop"):
            run = find_open(agent, sid, aid)
            if run:
                run["end"] = ts
                run["last"] = ts
                run["open_tools"] = 0
                open_by_key.pop(key, None)
            console.append((ts, agent, "완료"))

        elif ev == "sessionEnd":
            # A session ending with open runs means those runs did not emit
            # their normal Stop/SubagentStop event.
            for active_key, run in list(open_by_key.items()):
                if run["sid"] == sid:
                    run["aborted"] = True
                    run["end"] = ts
                    run["last"] = ts
                    open_by_key.pop(active_key, None)
            console.append((ts, agent, "세션 종료"))

    def status_of(run):
        if run["aborted"]:
            return ST_ABORTED
        if run["end"] is not None:
            return ST_DONE
        if now - run["last"] > STALL_SEC:
            return ST_STALLED
        return ST_WORKING

    def run_view(run):
        status = status_of(run)
        end = run["end"] if run["end"] is not None else now
        return {
            "agent": run["agent"],
            "status": status,
            "task": run["task"] or "",
            "stage": run["stage"],
            "session": str(run["sid"])[:8] if run["sid"] != "unknown" else "-",
            "start": clock(run["start"]),
            "last": clock(run["last"]),
            "duration": int(max(0, end - run["start"])),
            "idle": int(max(0, now - run["last"])),
            "tool_running": run["open_tools"] > 0 and status == ST_WORKING,
        }

    agents = [MAIN_AGENT] + sorted({r["agent"] for r in runs if r["agent"] != MAIN_AGENT})
    cards = []
    for agent in agents:
        mine = [r for r in runs if r["agent"] == agent]
        active = [r for r in mine if status_of(r) in (ST_WORKING, ST_STALLED)]
        card = {
            "agent": agent,
            "active": [run_view(r) for r in reversed(active)],
            "waiting": [],
            "latest": run_view(mine[-1]) if mine else None,
            "status": ST_IDLE,
        }
        if active:
            card["status"] = card["active"][0]["status"]
        elif mine:
            last_status = status_of(mine[-1])
            last_end = mine[-1]["end"] or mine[-1]["last"]
            if now - last_end <= RECENT_SEC:
                card["status"] = last_status
        cards.append(card)

    history = [run_view(r) for r in reversed(runs)][:30]
    counts = {s: 0 for s in (ST_WORKING, ST_STALLED, ST_ABORTED, ST_DONE)}
    for run in runs:
        counts[status_of(run)] += 1

    return {
        "now": clock(now),
        "stall_min": STALL_SEC // 60,
        "cards": cards,
        "counts": counts,
        "history": history,
        "console": [{"t": clock(t), "agent": a, "text": msg} for t, a, msg in console[-MAX_CONSOLE:]],
        "log": str(LOG),
    }

class Handler(BaseHTTPRequestHandler):
    server_version = "ClaudeAgentMonitor"

    def log_message(self, *args):
        pass

    def send_body(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return self.send_body(403, b"forbidden", "text/plain")
        path = self.path.split("?")[0]
        if path == "/api/state":
            try:
                body = json.dumps(build_state(), ensure_ascii=False).encode("utf-8")
                return self.send_body(200, body, "application/json; charset=utf-8")
            except Exception as exc:
                body = json.dumps({"error": type(exc).__name__}).encode("utf-8")
                return self.send_body(500, body, "application/json; charset=utf-8")
        if path in ("/", "/index.html"):
            try:
                return self.send_body(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            except FileNotFoundError:
                return self.send_body(404, b"index.html not found", "text/plain")
        return self.send_body(404, b"not found", "text/plain")

if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Claude Agent Monitor: http://{HOST}:{PORT} (log: {LOG}, stall: {STALL_SEC // 60} min)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
