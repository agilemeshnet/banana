"""Engrams: the working answer at the apex of a discussion.

The rule this follows:

  "A multitude of discussion ends in an engram which is like at the apex of different nodes. We
  can always go back and look at what the other nodes have said, but the working solution is
  going to be based on the latest chronological engram."

  "Unless we come across new information and then we can research it by going, traversing back
  chronologically through the discussions before."

An engram is one :Engram node, composed by hand:
  - motion_towards: the working answer, in plain words;
  - ts: when the discussion settled (event time, UTC). "Latest" is judged by this, not by when
    the engram was saved;
  - created / timestamp: when it was composed (written time);
  - DERIVED_FROM links down to the notes it settles, and to conversation turns where given;
  - constituents: the titles of what it settles, stored as ONE JSON string. Never a list: the
    recall engine reads engram properties with toString(), which refuses a list.
A later engram of the same name SUPERSEDES the earlier one (new to old) and links down to its
own discussion. Nothing is erased. "banana 4d ask" leads with the newest engram in a chain, read
alone; "banana 4d back" walks down the chain.

The agent label on engrams is a setting, BANANA_ENGRAM_AGENT. Every write is a CREATE through
the append-only client.

  banana engram compose --name N --title T --text "..." --settled WHEN
                        [--note ID_OR_TITLE ...] [--topic NAME ...] [--turn TURN_ID ...] [--dry-run]
  banana engram show NAME       the chain, newest first, with what each version settles
  banana engram list            the working answers
"""
import datetime as dt
import json
import re

from . import config, notes, recall

KIND = "note-engram"

P_FIELDS = """p.id AS id, coalesce(p.title, '') AS title, p.status AS status, p.source_file AS f,
       p.happened_start AS hs, p.happened_kind AS kind, p.written_by AS wb"""

Q_NOTE_ID = f"""
MATCH (p:Passage) WHERE p.id = $ref OR p.id STARTS WITH $ref OR p.id ENDS WITH $ref
RETURN {P_FIELDS} LIMIT 5
"""

Q_NOTE_TITLE = f"""
MATCH (p:Passage) WHERE toLower(p.title) = toLower($ref) AND {recall.CURRENT}
RETURN {P_FIELDS} LIMIT 5
"""

Q_NOTE_TOPIC = f"""
MATCH (p:Passage)-[:ABOUT]->(t:Topic {{scope: $scope}})
WHERE toLower(t.name) = toLower($topic) AND {recall.CURRENT}
RETURN DISTINCT {P_FIELDS}
"""

Q_TURNS = """
MATCH (t:ConversationTurn) WHERE t.turn_id IN $ids
RETURN t.turn_id AS id, coalesce(t.role, '') AS role, coalesce(t.speaker, t.role, '') AS speaker,
       coalesce(t.ts, toString(t.timestamp)) AS ts, left(coalesce(t.content, ''), 6000) AS head
"""

Q_HEAD = """
MATCH (e:Engram {agent: $agent, name: $name})
WHERE NOT EXISTS { (:Engram)-[:SUPERSEDES]->(e) }
RETURN elementId(e) AS eid, coalesce(e.version, 1) AS v, coalesce(e.motion_towards, '') AS text,
       coalesce(e.constituents, '[]') AS constituents, e.ts AS ts
"""

Q_CREATE = """
CREATE (e:Engram {agent: $agent, kind: $kind, name: $name, title: $title, motion_towards: $text,
                  constituents: $constituents, n_shapes: $n, version: $v, ts: $ts, settled_at: $settled,
                  discussion_start: $start, created: toString(datetime()), composed_by: $by,
                  origin: 'graph'})
SET e.timestamp = datetime()
RETURN elementId(e) AS eid
"""

Q_SUPERSEDES = """
MATCH (e:Engram) WHERE elementId(e) = $e
MATCH (old:Engram) WHERE elementId(old) = $old
CREATE (e)-[:SUPERSEDES {at: datetime()}]->(old)
"""

Q_FROM_NOTES = """
MATCH (e:Engram) WHERE elementId(e) = $e
UNWIND $ids AS pid
MATCH (p:Passage {id: pid})
CREATE (e)-[:DERIVED_FROM {role: 'discussion'}]->(p)
"""

Q_FROM_TURNS = """
MATCH (e:Engram) WHERE elementId(e) = $e
UNWIND $ids AS tid
MATCH (t:ConversationTurn {turn_id: tid})
CREATE (e)-[:DERIVED_FROM {role: 'turn'}]->(t)
"""

Q_CHAIN = """
MATCH (h:Engram {agent: $agent, name: $name})
WHERE NOT EXISTS { (:Engram)-[:SUPERSEDES]->(h) }
MATCH (h)-[:SUPERSEDES*0..20]->(e:Engram)
OPTIONAL MATCH (e)-[r:DERIVED_FROM]->(n)
WITH e, collect(CASE WHEN n IS NULL THEN NULL ELSE {
       label: head(labels(n)), role: coalesce(r.role, ''), title: coalesce(n.title, ''), id: n.id,
       hs: n.happened_start, kind: n.happened_kind, wb: n.written_by, speaker: coalesce(n.speaker, n.role, ''),
       ts: coalesce(n.ts, toString(n.timestamp)), body: left(coalesce(n.content, n.text, ''), 6000)} END) AS nodes
RETURN coalesce(e.version, 1) AS v, coalesce(e.title, e.name) AS title, coalesce(e.motion_towards, '') AS text,
       e.ts AS ts, toString(e.timestamp) AS composed, nodes
ORDER BY v DESC
"""

Q_LIST = """
MATCH (e:Engram {agent: $agent})
WHERE NOT EXISTS { (:Engram)-[:SUPERSEDES]->(e) }
OPTIONAL MATCH (e)-[:DERIVED_FROM]->(n)
RETURN e.name AS name, coalesce(e.title, e.name) AS title, coalesce(e.version, 1) AS v, e.ts AS ts,
       count(n) AS settles
ORDER BY e.ts DESC
"""

Q_COUNT = """
MATCH (e:Engram {agent: $agent})
RETURN count(e) AS total, sum(CASE WHEN EXISTS { (:Engram)-[:SUPERSEDES]->(e) } THEN 0 ELSE 1 END) AS heads
"""


class EngramError(ValueError):
    pass


def local(ts):
    """A time string from the graph (UTC with Z or an offset, or naive local) as naive local time."""
    if not ts:
        return None
    s = re.sub(r"\[.*\]$", "", str(ts)).replace("Z", "+00:00")
    s = re.sub(r"(\.\d{6})\d+", r"\1", s)
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return config.from_utc(t) if t.tzinfo else t


def stamp(t) -> str:
    return f"{t.day} {t:%b %Y %H:%M}" if t else "?"


def clean(text: str, n: int = 80) -> str:
    """A turn's own words: tags out, whitespace collapsed, cut to n characters."""
    t = re.sub(r"<[^>]+>", " ", text or "")
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " ..."


def node_time(n: dict):
    if n.get("label") == "Passage":
        if n.get("kind") in ("stated", "inferred") and n.get("hs"):
            return local(n["hs"])
        return local(n.get("wb"))
    return local(n.get("ts"))


def find_note(client, ref: str) -> dict:
    rows = client.run(Q_NOTE_ID, {"ref": ref}, read_only=True)
    exact = [r for r in rows if r["id"] == ref]
    rows = exact or rows or client.run(Q_NOTE_TITLE, {"ref": ref}, read_only=True)
    if len(rows) != 1:
        raise EngramError(f"note '{ref}': found {len(rows)} notes, expected 1. Give a note id, or the "
                          "exact title of a current note.")
    return rows[0]


def settled_time(when: str) -> dt.datetime:
    """When the discussion settled, as naive local time. A bare date means the end of that day."""
    try:
        d, prec = notes.parse_when(when)
    except notes.NoteError as e:
        raise EngramError(str(e).replace("--when", "--settled"))
    if d is None:
        raise EngramError("An engram needs to know when the discussion settled: --settled now, or a date and time.")
    now = config.now().replace(tzinfo=None, microsecond=0)
    if prec in ("day", "month", "year"):
        d = notes.end_of(d, prec) - dt.timedelta(seconds=1)
    return min(d, now)


def compose(client, name, title, text, settled, note_refs=None, topics=None, turn_ids=None,
            by=None, dry_run=False) -> str:
    name = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    text = (text or "").strip()
    if not name:
        raise EngramError("An engram needs a name: a short handle such as 'watering-rule'.")
    if not text:
        raise EngramError("An engram needs its working answer: --text, or - to read it from standard input.")
    agent = config.engram_agent()
    at = settled_time(settled)
    at_utc = config.to_utc(at)

    ps = {}
    for ref in note_refs or []:
        p = find_note(client, ref)
        ps[p["id"]] = p
    for topic in topics or []:
        rows = client.run(Q_NOTE_TOPIC, {"topic": topic, "scope": config.SCOPE}, read_only=True)
        if not rows:
            raise EngramError(f"No current notes about the topic '{topic}'.")
        for p in rows:
            ps[p["id"]] = p
    turn_ids = list(dict.fromkeys(turn_ids or []))
    turns = client.run(Q_TURNS, {"ids": turn_ids}, read_only=True) if turn_ids else []
    if len(turns) != len(turn_ids):
        raise EngramError(f"turns: found {len(turns)} of {len(turn_ids)}. Give each turn's turn_id.")
    if not ps and not turns:
        raise EngramError("An engram settles a discussion: name its notes with --note or --topic.")

    nodes = [dict(p, label="Passage") for p in ps.values()] + [dict(t, label="ConversationTurn") for t in turns]
    for n in nodes:
        n["t"] = node_time(n)
    late = [n for n in nodes if n["t"] and n["t"] > at + dt.timedelta(minutes=1)]
    if late:
        raise EngramError(f"{len(late)} of its notes happened after the settled time ({stamp(at)}); settle it later. "
                          f"The latest: {max(late, key=lambda n: n['t']).get('title') or 'a turn'}")
    plist = sorted(ps.values(), key=lambda p: node_time(dict(p, label="Passage")) or dt.datetime.min)
    constituents = [f"{p['title']} [{p['id']}]" for p in plist] + \
                   [f"{t['speaker'] or 'turn'}, {stamp(local(t['ts']))}: {clean(t['head'])}" for t in turns]
    times = [n["t"] for n in nodes if n["t"]]
    # a note dated only by its day counts from midnight; a timed node that same day starts it more truly
    first = min(times) if times else None
    timed = [t for t in times if (t.hour, t.minute, t.second) != (0, 0, 0)]
    start = min(timed) if timed and min(timed).date() == first.date() else first

    head = client.run(Q_HEAD, {"agent": agent, "name": name}, read_only=True)
    head = head[0] if head else None
    if head:
        try:
            old = json.loads(head["constituents"]) if isinstance(head["constituents"], str) else list(head["constituents"])
        except ValueError:
            old = []
        if head["text"] == text and sorted(old) == sorted(constituents):
            return f"unchanged: {name} v{head['v']} already says this, from the same notes; nothing written"
        head_at = local(head["ts"])
        if head_at and at < head_at:
            raise EngramError(f"{name} v{head['v']} settled {stamp(head_at)}, after this one ({stamp(at)}). The working "
                              "answer is the latest by when it settled, so a replacement must settle later.")
    v = head["v"] + 1 if head else 1
    params = dict(agent=agent, kind=KIND, name=name, title=(title or name).strip(), text=text,
                  constituents=json.dumps(constituents, ensure_ascii=False),      # one string, never a list
                  n=len(constituents), v=v, ts=at_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  settled=at.isoformat(timespec="seconds"),
                  start=start.isoformat(timespec="seconds") if start else None,
                  by=by or config.get("BANANA_NAME") or "Banana")
    lines = [f"engram {name} v{v}: {params['title']}",
             f"  settled {stamp(at)} ({config.tz_label()}), the discussion ran from {stamp(start)}",
             f"  {'replaces v' + str(head['v']) + ', which is kept' if head else 'first in its chain'}; "
             f"settles {len(ps)} note{'' if len(ps) == 1 else 's'} and {len(turns)} conversation turn{'' if len(turns) == 1 else 's'}"]
    lines += [f"    - {s[:110]}" for s in constituents]
    if dry_run:
        return "\n".join(lines + ["dry run: nothing written"])
    eid = client.run(Q_CREATE, params)[0]["eid"]
    if head:
        client.run(Q_SUPERSEDES, {"e": eid, "old": head["eid"]})
    if ps:
        client.run(Q_FROM_NOTES, {"e": eid, "ids": list(ps)})
    if turns:
        client.run(Q_FROM_TURNS, {"e": eid, "ids": [t["id"] for t in turns]})
    return "\n".join(lines + [f"composed: {name} v{v} is now the working answer"])


def show(client, name: str) -> str:
    chain = client.run(Q_CHAIN, {"agent": config.engram_agent(), "name": name}, read_only=True)
    if not chain:
        return f"No engram named '{name}'. See them with: banana engram list"
    lines = []
    for k, e in enumerate(chain):
        label = "the working answer" if k == 0 else "replaced by the one above"
        lines.append(f"v{e['v']} ({label}): {e['title']}, settled {stamp(local(e['ts']))}, "
                     f"composed {stamp(local(e['composed']))}")
        lines.append("  " + e["text"].replace("\n", "\n  "))
        nodes = [n for n in e["nodes"] if n]
        nodes.sort(key=lambda n: node_time(n) or dt.datetime.min, reverse=True)
        lines.append("  what it settles, newest first:")
        for n in nodes:
            t = node_time(n)
            if n["label"] == "Passage":
                lines.append(f"    {stamp(t):18} {n['title'][:60]}   id {n['id']}")
            else:
                lines.append(f"    {stamp(t):18} {n['speaker'] or 'turn'} said: {clean(n['body'], 100)}")
        lines.append("")
    return "\n".join(lines).rstrip()


def list_text(client) -> str:
    rows = client.run(Q_LIST, {"agent": config.engram_agent()}, read_only=True)
    if not rows:
        return ("No engrams yet. When a discussion settles, compose its working answer with:\n"
                "  banana engram compose --name NAME --title TITLE --text \"...\" --settled now --topic TOPIC")
    lines = ["The working answers (the newest engram in each chain), latest settled first:", ""]
    for r in rows:
        lines.append(f"  {stamp(local(r['ts'])):18} {r['name']:28} v{r['v']}  {r['title'][:50]}   "
                     f"(settles {r['settles']})")
    return "\n".join(lines)


def counts(client) -> dict:
    return client.run(Q_COUNT, {"agent": config.engram_agent()}, read_only=True)[0]
