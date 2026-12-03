#!/usr/bin/env python3
"""Append one made-up row to a Claude Code style transcript (JSONL), for the hook tests.

  fake_transcript.py FILE user "text"
  fake_transcript.py FILE assistant "text" [context_tokens]
  fake_transcript.py FILE edit /some/file.txt
  fake_transcript.py FILE compact
"""
import datetime
import json
import sys
import uuid

path, kind = sys.argv[1], sys.argv[2]
arg = sys.argv[3] if len(sys.argv) > 3 else ""
now = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
row = {"uuid": str(uuid.uuid4()), "timestamp": now, "sessionId": "test-session", "cwd": "/tmp/made-up"}
if kind == "user":
    row.update(type="user", message={"role": "user", "content": arg})
elif kind == "assistant":
    tokens = int(sys.argv[4]) if len(sys.argv) > 4 else 12000
    row.update(type="assistant", message={"role": "assistant", "model": "test-model",
                                          "content": [{"type": "text", "text": arg}],
                                          "usage": {"input_tokens": tokens}})
elif kind == "edit":
    row.update(type="assistant", message={"role": "assistant", "model": "test-model", "content": [
        {"type": "tool_use", "name": "Edit", "input": {"file_path": arg}}], "usage": {"input_tokens": 15000}})
elif kind == "compact":
    row.update(type="system", subtype="compact_boundary",
               compactMetadata={"trigger": "manual", "preTokens": 150000, "postTokens": 9000})
else:
    sys.exit("unknown row kind")
with open(path, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(row) + "\n")
