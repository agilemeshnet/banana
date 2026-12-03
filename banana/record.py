"""The conversation record: every turn of every session, kept in the graph on this computer.

  (:Session {session_id})-[:CONTAINS_TURN]->(:ConversationTurn {turn_id, role, content, ts, ...})
  (ConversationTurn)-[:FOLLOWED_BY]->(ConversationTurn)

Additive only: each turn is written once (MERGE on its id), so running this twice adds nothing.
Secrets are cut out first (scrub.py). Turn it off with BANANA_RECORD=off.
"""
import json

from . import config, scrub, transcript

MAX_CHARS = 20000

Q_TURNS = """
UNWIND $rows AS r
MERGE (t:ConversationTurn {turn_id: r.turn_id})
ON CREATE SET t += r.props, t.timestamp = datetime(r.ts), t.ts = toString(datetime(r.ts)),
              t.recorded_at = datetime(), t.agent = $agent
MERGE (s:Session {session_id: r.session_id})
ON CREATE SET s.started = toString(datetime(r.ts)), s.cwd = r.cwd, s.recorded_at = datetime(),
              s.agent = $agent
MERGE (s)-[:CONTAINS_TURN]->(t)
"""

Q_FOLLOW = """
UNWIND $pairs AS p
MATCH (a:ConversationTurn {turn_id: p[0]})
MATCH (b:ConversationTurn {turn_id: p[1]})
MERGE (a)-[:FOLLOWED_BY]->(b)
"""


def state_path():
    return config.runtime() / "state" / "record.json"


def load_state() -> dict:
    try:
        return json.loads(state_path().read_text())
    except Exception:
        return {}


def save_state(state: dict) -> None:
    try:
        state_path().parent.mkdir(parents=True, exist_ok=True)
        state_path().write_text(json.dumps(state))
    except Exception:
        pass


def to_rows(turns: list, session_id: str) -> list:
    name = config.get("BANANA_NAME") or "Banana"
    out = []
    cwd = next((t.get("cwd") for t in turns if t.get("cwd")), None)
    for i, t in enumerate(turns):
        content, removed = scrub.scrub(t["text"])
        cut = len(content) > MAX_CHARS
        props = {"turn_id": f"cc-{t['uuid']}", "session_id": session_id, "sequence": i,
                 "role": t["role"], "speaker": "user" if t["role"] == "user" else name,
                 "content": content[:MAX_CHARS], "chars": len(content), "truncated": cut,
                 "secrets_removed": removed, "origin": "transcript"}
        if t.get("model"):
            props["model"] = t["model"]
        out.append({"turn_id": props["turn_id"], "session_id": session_id, "ts": t["ts"],
                    "cwd": cwd, "props": props})
    return out


def record(client, transcript_path, session_id: str, final: bool = False, last_message: str = "") -> dict:
    """Write the session's turns that are not yet in the graph. Returns counts.

    The last assistant turn is written only when it is complete: at the end of the session
    (final), or when it ends with the reply the Stop hook reports. Otherwise it waits for the
    next call, because a turn already written is never changed.
    """
    turns = transcript.turns(transcript_path)
    if turns and not turns[-1]["closed"] and not final:
        tail = " ".join((last_message or "").split())[-80:]
        if not tail or not " ".join(turns[-1]["text"].split()).endswith(tail):
            turns = turns[:-1]
    rows = to_rows(turns, session_id)
    state = load_state()
    seen = state.get(session_id) or {}
    done = int(seen.get("written") or 0)
    if done > len(rows) or (done and rows[done - 1]["turn_id"] != seen.get("last")):
        done = 0                      # the state disagrees with the file: check it all (MERGE is safe)
    new = rows[done:]
    for i in range(0, len(new), 50):
        client.run(Q_TURNS, {"rows": new[i:i + 50], "agent": config.AGENT})
    pairs = [[rows[i - 1]["turn_id"], rows[i]["turn_id"]] for i in range(max(1, done), len(rows))]
    if pairs:
        client.run(Q_FOLLOW, {"pairs": pairs})
    if rows:
        state[session_id] = {"written": len(rows), "last": rows[-1]["turn_id"]}
        save_state(state)
    return {"turns": len(rows), "new": len(new),
            "secrets_removed": sum(r["props"]["secrets_removed"] for r in new)}
