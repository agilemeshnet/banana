"""The Claude Code hooks. Each reads the JSON that Claude Code sends on standard input.

  banana hook session-start   wake at the start of a session; after a compaction, rehydrate
  banana hook prompt          on every third message, ground it in the nearest notes
                              (BANANA_FEEDER: plain meaning search, or 4d recall, or off)
  banana hook pre-compact     write a checkpoint to the graph before the context is compacted
  banana hook stop            speak the first sentence of the reply; record the conversation
  banana hook session-end     record the last turn of the conversation; place new notes into
                              the Vista lattice if one exists (it never mints one)

A hook must never get in the way of the session, so every failure ends quietly with exit 0 and
one line in RUNTIME/logs/hooks.jsonl. What session-start and prompt print is added to the
assistant's context by Claude Code.
"""
import datetime as dt
import json
import re
import sys
import time

from . import config, db, embed, recall, record, scrub, transcript, voice, wake
from .client import GraphClient


def read_payload() -> dict:
    try:
        data = json.loads(sys.stdin.read() or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def ensure_db() -> str:
    """'' when the database answers; otherwise a plain sentence about what is wrong."""
    if db.answering():
        return ""
    if not db.installed():
        return "Banana's database is not installed. Run install.sh in the Banana folder."
    if not config.is_on("BANANA_AUTOSTART"):
        return "Banana's database is not running. Start it with: banana db start"
    result = db.start(wait=75)
    return "" if result in ("started", "already running") else f"Banana's database did not start ({result})."


# ---------------------------------------------------------------------------
# SessionStart: wake, or rehydrate after a compaction
# ---------------------------------------------------------------------------
def session_start(payload: dict) -> int:
    source = str(payload.get("source") or "startup")
    transcript.log_event("SessionStart", payload, source=source, status="fired")
    problem = ensure_db()
    if problem:
        print(f"{wake.date_line()}\n{problem} Until it is back you have no memory: say so if asked, "
              "and check with: banana doctor")
        transcript.log_event("SessionStart", payload, source=source, status="no-database", error=problem)
        return 0
    sid = str(payload.get("session_id") or "")
    with GraphClient(timeout=8.0) as c:
        try:
            embed.fill_missing(c)
        except Exception:
            pass
        if source != "compact":
            print(wake.text(c, session_id=sid))
            transcript.log_event("SessionStart", payload, source=source, status="woke", vista=place_notes(c))
            return 0
        # After a compaction no new message can have arrived yet, so the last prompts in the
        # transcript are the ones that were just compacted away.
        scanned = transcript.scan(payload.get("transcript_path", ""))
        topic = " / ".join(p["text"].strip() for p in scanned["prompts"][-3:])[:500]
        parts = ["CONTEXT WAS JUST COMPACTED. The summary above is a cache; your memory is the graph. "
                 "Grounding from the graph follows.\n", wake.text(c, session_id=sid)]
        cp = wake.last_checkpoint(c)
        if cp:
            parts += ["\n## Checkpoint written just before the compaction", str(cp["notes"])[:1500]]
        if topic:
            try:
                rows = recall.by_meaning(c, topic, k=4, timeout=8.0, skip=recall.UNPROMPTED_SKIP)
                if rows:
                    parts += ["\n## Notes nearest to what was being discussed",
                              "\n".join(feeder_line(r, 300) for r in rows)]
            except Exception:
                pass
        parts.append("\nPick up the thread from here without asking what you were doing, and without "
                     "reciting this unless asked.")
        print("\n".join(parts))
        transcript.log_event("SessionStart", payload, source=source, status="rehydrated", topic=topic[:120])
    return 0


# ---------------------------------------------------------------------------
# UserPromptSubmit: the feeder, every third message
# ---------------------------------------------------------------------------
def state_file(session_id: str):
    sid = re.sub(r"[^A-Za-z0-9_-]", "", session_id) or "unknown"
    d = config.runtime() / "state" / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{sid}.json"


def feeder_line(r: dict, width: int = 220) -> str:
    body = " ".join(r["text"].split())
    if len(body) > width:
        body = body[:width - 3] + "..."
    return f"- [{recall.show_date(r['ts'], r['prec'])}] {r['title']}: {body}"


def feed(prompt: str, turn: int) -> str:
    mode = config.get("BANANA_FEEDER").strip().lower()
    if mode == "off" or not prompt.strip():
        return ""
    t0 = time.time()
    floor = float(config.get("BANANA_FEEDER_MIN_SCORE") or 0)
    if mode == "4d":
        # Fed from 4D recall: the working answers nearest to this message. If the 4D layer is
        # missing or fails, the plain feeder below takes over and the log says why.
        try:
            from . import recall4d
            with GraphClient(timeout=3.0) as c:
                lines = recall4d.feed(c, prompt[:500], k=3, floor=floor, timeout=4.0)
            if not lines:
                return ""
            ms = int((time.time() - t0) * 1000)
            return (f"GROUNDING (message {turn}, from 4D recall over your own notes, {ms} ms). "
                    "Nearest to this message:\n" + "\n".join(lines)
                    + "\nAn engram is the working answer of a settled discussion. For more: "
                      "banana 4d ask \"question\"")
        except Exception as e:
            transcript.log_event("UserPromptSubmit", {}, status="4d-feeder-fell-back",
                                 error=f"{type(e).__name__}: {e}"[:200])
    with GraphClient(timeout=3.0) as c:
        rows = recall.by_meaning(c, prompt[:500], k=3, timeout=4.0, skip=recall.UNPROMPTED_SKIP)
    rows = [r for r in rows if (r.get("score") or 0) >= floor]
    if not rows:
        return ""
    ms = int((time.time() - t0) * 1000)
    return (f"GROUNDING (message {turn}, from your own notes, {ms} ms). Nearest to this message:\n"
            + "\n".join(feeder_line(r) for r in rows)
            + "\nUse these if they help. For more: banana recall \"question\" --history")


def _is_current(prompt_row: dict, prompt: str) -> bool:
    if prompt and prompt_row["text"].strip() == prompt.strip():
        return True
    ts = transcript.parse_ts(prompt_row["ts"])
    return ts is not None and dt.datetime.now(dt.timezone.utc) - ts < dt.timedelta(seconds=15)


def _rehydrated(session_id: str, boundary_ts: str) -> bool:
    since = (transcript.parse_ts(boundary_ts) or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(minutes=2)
    for e in transcript.events():
        if (e.get("event") == "SessionStart" and e.get("status") == "rehydrated"
                and e.get("session_id") == session_id):
            at = transcript.parse_ts(e.get("at", ""))
            if at and at >= since:
                return True
    return False


def prompt(payload: dict) -> int:
    session_id = str(payload.get("session_id") or "")
    text = str(payload.get("prompt") or "")
    scanned = transcript.scan(payload.get("transcript_path", ""))
    prompts = scanned["prompts"]
    if not (prompts and _is_current(prompts[-1], text)):
        prompts = prompts + [{"i": 1 << 60, "ts": transcript.now_iso(), "text": text}]
    turn = len(prompts)
    path = state_file(session_id)
    try:
        state = json.loads(path.read_text())
    except Exception:
        state = None
    last = scanned["boundaries"][-1] if scanned["boundaries"] else None
    epoch = last["i"] if last else -1
    out = []

    # First message after a compaction: if the SessionStart rehydrate did not run, do it here.
    if last is not None:
        if state is None:
            earlier = [p for p in transcript.after_last_boundary(prompts, scanned) if p is not prompts[-1]]
            handled = epoch if earlier else None
        else:
            handled = state.get("handled_boundary")
        if handled != epoch and not _rehydrated(session_id, last["ts"]):
            try:
                with GraphClient(timeout=5.0) as c:
                    cp = wake.last_checkpoint(c)
                    out.append("CONTEXT WAS COMPACTED and the start-up rehydrate did not run. From the graph:\n"
                               + wake.text(c, session_id=session_id)
                               + (f"\n\n## Last checkpoint\n{str(cp['notes'])[:1500]}" if cp else ""))
            except Exception:
                out.append("Context was compacted. Ground yourself with: banana wake")
    state = state or {}
    if state.get("epoch") != epoch:
        state["epoch"], state["band"] = epoch, 0
    state["handled_boundary"] = epoch if last is not None else None

    # The feeder: every third message is grounded in the nearest notes.
    every = max(1, int(config.get("BANANA_FEEDER_EVERY") or 3))
    fed = False
    if turn % every == 0:
        try:
            grounding = feed(text or prompts[-1]["text"], turn)
            if grounding:
                out.append(grounding)
                fed = True
        except Exception as e:
            transcript.log_event("UserPromptSubmit", payload, status="feeder-failed", error=str(e)[:200])

    # Context warnings: once per band per compaction.
    window = int(config.get("BANANA_CONTEXT_WINDOW") or 200000)
    ctx = int(scanned["context_tokens"] or 0)
    band = 2 if ctx >= 0.8 * window else 1 if ctx >= 0.6 * window else 0
    if band > int(state.get("band") or 0):
        if band == 2:
            out.append(f"CONTEXT NEARLY FULL ({ctx // 1000}K of {window // 1000}K tokens). A compaction is "
                       "near. Write down now, with 'banana remember', the decisions, facts and open "
                       "tasks from this session that are not yet in your memory.")
        else:
            out.append(f"Context checkpoint ({ctx // 1000}K of {window // 1000}K tokens). Anything worth "
                       "keeping from this session should go into your memory with 'banana remember'.")
        state["band"] = band
    state["turns"] = turn
    try:
        path.write_text(json.dumps(state))
    except Exception:
        pass
    transcript.log_event("UserPromptSubmit", payload, status="fed" if fed else "quiet", turn=turn)
    if out:
        print("\n\n".join(out))
    return 0


# ---------------------------------------------------------------------------
# PreCompact: a checkpoint in the graph before the context is compacted
# ---------------------------------------------------------------------------
Q_CHECKPOINT = """
CREATE (d:DiaryEntry)
SET d += $props, d.timestamp = datetime(), d.ts = toString(datetime())
RETURN d.ts AS ts
"""


def build_checkpoint(payload: dict) -> dict:
    scanned = transcript.scan(payload.get("transcript_path", ""))
    prompts = transcript.after_last_boundary(scanned["prompts"], scanned)
    edits = []
    for e in transcript.after_last_boundary(scanned["edits"], scanned):
        if e["path"] in edits:
            edits.remove(e["path"])
        edits.append(e["path"])
    edits = edits[-40:]
    session_id = str(payload.get("session_id") or "")
    trigger = str(payload.get("trigger") or "unknown")
    ctx = int(scanned["context_tokens"] or 0)
    lines = [f"Session {session_id[:8]} compacting ({trigger}) at {ctx // 1000}K tokens, "
             f"{len(prompts)} messages from the user since the last compaction.",
             "The user's last messages:"]
    lines += [f"- [{p['ts'][11:16]} UTC] {scrub.scrub(' '.join(p['text'].split())[:300])[0]}"
              for p in prompts[-5:]] or ["- none"]
    lines += ["Files edited:"] + ([f"- {p}" for p in edits] or ["- none"])
    return {"agent": config.AGENT, "kind": "checkpoint",
            "action": f"Checkpoint before {trigger} compaction", "notes": "\n".join(lines),
            "session_id": session_id, "trigger": trigger, "context_tokens": ctx,
            "prompts_since_compaction": len(prompts), "files": edits, "origin": "graph"}


def pre_compact(payload: dict) -> int:
    transcript.log_event("PreCompact", payload, source=payload.get("trigger"), status="fired")
    props = build_checkpoint(payload)
    with GraphClient(timeout=8.0) as c:
        c.run(Q_CHECKPOINT, {"props": props})
        if config.is_on("BANANA_RECORD"):
            try:
                record.record(c, payload.get("transcript_path", ""), props["session_id"])
            except Exception:
                pass
    transcript.log_event("PreCompact", payload, source=props["trigger"], status="checkpointed",
                         context_tokens=props["context_tokens"])
    return 0


# ---------------------------------------------------------------------------
# Stop and SessionEnd: the voice and the conversation record
# ---------------------------------------------------------------------------
def last_reply(payload: dict) -> str:
    msg = payload.get("last_assistant_message")
    if isinstance(msg, str) and msg.strip():
        return msg
    turns = transcript.turns(payload.get("transcript_path", ""))
    return turns[-1]["text"] if turns and turns[-1]["role"] == "assistant" else ""


def stop(payload: dict) -> int:
    reply = last_reply(payload)
    said = "skipped"
    if not payload.get("agent_id"):           # a helper agent's reply is not spoken
        try:
            sentence = voice.first_sentence(reply)
            said = voice.speak(sentence)
        except Exception as e:
            said = f"failed: {e}"[:120]
    written = _record(payload, final=False, last_message=reply)
    transcript.log_event("Stop", payload, status="done", voice=said, **written)
    return 0


def place_notes(client=None) -> str:
    """Place notes written since the last mint into the Vista lattice, if there is one. Nothing
    here ever mints a lattice, and a failure is one word in the hook log, never an error."""
    try:
        from . import vista
        if client is not None:
            return vista.auto_assign(client)
        with GraphClient(timeout=8.0) as c:
            return vista.auto_assign(c)
    except Exception as e:
        return f"failed: {type(e).__name__}: {e}"[:160]


def session_end(payload: dict) -> int:
    written = _record(payload, final=True)
    transcript.log_event("SessionEnd", payload, status="done", vista=place_notes(), **written)
    return 0


def _record(payload: dict, final: bool, last_message: str = "") -> dict:
    if not config.is_on("BANANA_RECORD"):
        return {"record": "off"}
    try:
        with GraphClient(timeout=8.0) as c:
            r = record.record(c, payload.get("transcript_path", ""), str(payload.get("session_id") or ""),
                              final=final, last_message=last_message)
        return {"record": "on", "turns": r["turns"], "new": r["new"], "secrets_removed": r["secrets_removed"]}
    except Exception as e:
        return {"record": "failed", "error": str(e)[:200]}


HOOKS = {"session-start": session_start, "prompt": prompt, "pre-compact": pre_compact, "stop": stop,
         "session-end": session_end}


def run(name: str) -> int:
    payload = read_payload()
    try:
        return HOOKS[name](payload) or 0
    except Exception as e:
        transcript.log_event(name, payload, status="failed", error=f"{type(e).__name__}: {e}"[:300])
        return 0
