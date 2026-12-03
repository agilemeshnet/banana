"""Reading a Claude Code session transcript, and the hooks' shared event log.

A transcript is a JSONL file, one row per line. Claude Code never shrinks it: on compaction it
appends a row {"type": "system", "subtype": "compact_boundary"}, so that row is the signal.
"""
import datetime as dt
import json
import re
from pathlib import Path

from . import config

EDIT_TOOLS = ("Edit", "Write", "NotebookEdit")
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>\s*", re.S)
COMMAND = re.compile(r"<command-name>\s*(.*?)\s*</command-name>", re.S)
COMMAND_ARGS = re.compile(r"<command-args>\s*(.*?)\s*</command-args>", re.S)
LOCAL_OUT = re.compile(r"^\s*<(?:local-command-stdout|local-command-stderr|local-command-caveat)>")


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def parse_ts(ts):
    try:
        return dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except Exception:
        return None


def prompt_text(row: dict):
    """The text of a message the user typed, or None for tool results, meta rows and summaries."""
    if row.get("type") != "user" or row.get("isSidechain"):
        return None
    if row.get("isMeta") or row.get("isCompactSummary") or row.get("toolUseResult"):
        return None
    content = (row.get("message") or {}).get("content")
    if isinstance(content, list):
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
            return None
        content = " ".join(c.get("text", "") for c in content
                           if isinstance(c, dict) and c.get("type") == "text")
    if not isinstance(content, str):
        return None
    if LOCAL_OUT.search(content):
        return None
    cmd = COMMAND.search(content)
    if cmd:
        args = COMMAND_ARGS.search(content)
        content = (cmd.group(1) + " " + (args.group(1) if args else "")).strip()
    content = REMINDER.sub("", content).strip()
    return content or None


def assistant_text(row: dict) -> str:
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    return "\n\n".join(c.get("text", "") for c in content or []
                       if isinstance(c, dict) and c.get("type") == "text" and c.get("text"))


def rows(transcript_path):
    p = Path(transcript_path or "")
    if not transcript_path or not p.exists():
        return
    with p.open(encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if isinstance(row, dict):
                yield i, row


def scan(transcript_path) -> dict:
    """One pass: the user's prompts, compaction boundaries, context size and files edited."""
    out = {"prompts": [], "boundaries": [], "context_tokens": 0, "edits": []}
    for i, row in rows(transcript_path):
        kind = row.get("type")
        if kind == "system" and row.get("subtype") == "compact_boundary":
            meta = row.get("compactMetadata") or {}
            out["boundaries"].append({"i": i, "ts": row.get("timestamp", ""),
                                      "trigger": meta.get("trigger", "")})
            out["context_tokens"] = int(meta.get("postTokens") or 0)
            continue
        if kind == "assistant" and not row.get("isSidechain"):
            msg = row.get("message") or {}
            usage = msg.get("usage") or {}
            total = sum(int(usage.get(k) or 0) for k in
                        ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            if total:
                out["context_tokens"] = total
            for c in msg.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") in EDIT_TOOLS:
                    args = c.get("input") or {}
                    path = args.get("file_path") or args.get("notebook_path")
                    if path:
                        out["edits"].append({"i": i, "path": path})
            continue
        text = prompt_text(row)
        if text is not None:
            out["prompts"].append({"i": i, "ts": row.get("timestamp", ""), "text": text})
    return out


def after_last_boundary(items: list, scanned: dict) -> list:
    start = scanned["boundaries"][-1]["i"] if scanned["boundaries"] else -1
    return [x for x in items if x["i"] > start]


def turns(transcript_path) -> list:
    """The conversation as turns: each user message, then the assistant's words until the next one.

    An assistant turn joins every piece of text it wrote between two user messages. 'closed' is
    True once a later user message exists, so the turn can no longer grow.
    """
    out, acc = [], None

    def flush(closed: bool):
        nonlocal acc
        if acc and acc["text"].strip():
            acc["closed"] = closed
            out.append(acc)
        acc = None

    for _i, row in rows(transcript_path):
        if row.get("isSidechain"):
            continue
        if row.get("type") == "assistant":
            text = assistant_text(row)
            if not text.strip():
                continue
            if acc is None:
                acc = {"role": "assistant", "uuid": row.get("uuid"), "ts": row.get("timestamp"),
                       "model": (row.get("message") or {}).get("model"), "text": text}
            else:
                acc["text"] += "\n\n" + text
            continue
        text = prompt_text(row)
        if text is not None:
            flush(True)
            out.append({"role": "user", "uuid": row.get("uuid"), "ts": row.get("timestamp"),
                        "cwd": row.get("cwd"), "text": text, "closed": True})
    flush(False)
    return [t for t in out if t.get("uuid") and t.get("ts")]


# ---------------------------------------------------------------------------
# One line per hook call, so it is possible to see afterwards which hooks ran
# ---------------------------------------------------------------------------
def events_log() -> Path:
    return config.runtime() / "logs" / "hooks.jsonl"


def log_event(event: str, payload: dict, **extra) -> None:
    try:
        path = events_log()
        path.parent.mkdir(parents=True, exist_ok=True)
        line = {"at": now_iso(), "event": event, "session_id": str(payload.get("session_id") or "")}
        line.update({k: v for k, v in extra.items() if v is not None})
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:
        pass


def events(max_lines: int = 500) -> list:
    try:
        lines = events_log().read_text(encoding="utf-8").splitlines()[-max_lines:]
    except Exception:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out
