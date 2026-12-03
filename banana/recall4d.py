"""4D recall: the notes read through space, time and settled answers. Read only.

Space   Vista blobs over the notes (vista.py) on the meaning map (embed.py). Blobs do not
        retrieve; they group what was found, so a restatement and its discussion arrive as one.
Time    two times per note (times.py): when it happened (stated, inferred or unknown) and when
        it was written, and the landmark register. Time labels and filters; it is never a
        coordinate. Every answer says how old it is, or that its time is unknown.
Recall  the willow-substrate engine (a separate MIT package, imported as installed, never
        edited). Its read-only store is handed Banana's own queries for notes and engrams; its
        word arms (sparse + BM25) vote with a meaning arm by weighted reciprocal rank. The
        meaning arm is always passed in explicitly and is always Banana's own: the Ollama
        embedder on this computer and the graph's vector index. The engine is never left to
        pick an embedding service for itself.
Lead    "A multitude of discussion ends in an engram which is like at the apex of different
        nodes ... the working solution is going to be based on the latest chronological engram."
        An engram (engram.py) leads the discussion it settles: the newest in its chain, read
        alone. "back" walks down it, newest first. Where no engram settles the best match,
        that note leads and the notes in its blob stand "behind it".

  banana 4d ask "question" [--when WINDOW] [--layer L ...] [--limit N] [--text] [--discussion] [--unknown]
  banana 4d back "question"        the working answer, then back through what came before it
  banana 4d slice WINDOW           what happened then, across layers
  banana 4d eval QUESTIONS.jsonl   measure: hit@1 and hit@5 for plain meaning search and for 4D

WINDOW: today | yesterday | "yesterday 6pm" | "3 Dec" | "3 Dec 12:00-14:00" | "Nov 2026" | 2026-11-20
        | 2026-11-20..2026-11-26 | "last week"      (in the configured time zone)
LAYERS: notes, engram, diary and conversation (slice), or a kind of note: fact, decision, ...
A session summary (kind summary) is a log, not an answer: ask, back and the feeder leave it out
unless it is asked for with --layer summary. Slice shows it in its place in time.
A seeded principle (kind foundation) takes no part in the vote: the store holds only the
assistant's own notes, and the meaning arm sets the principles aside, so they cannot move one of
its answers. Afterwards ask and back admit a principle by the rule plain recall uses: only when it
is the nearest hit in meaning or close behind it, and then behind every note of the assistant's
own that is nearer. Asked for by name (--layer foundation), they are in the vote like any other
note. The feeder never feeds one. Slice shows it in its place in time.

With no lattice the notes are simply not grouped; with no engram nothing leads but the notes
themselves; with an empty memory every command says so plainly.
"""
import datetime as dt
import json
import re
import time
import types
from collections import defaultdict

from . import config, embed
from . import recall as plain

FOUND_TOP = 15         # a later restatement may lead only if this question itself found it (fused top 15)
W_MEANING, W_WORDS, K_RRF = 1.0, 0.25, 60      # the weighted reciprocal-rank vote
LATTICE = "(:VistaLattice {member_kind: 'Passage', status: 'current'})"
CURRENT = """p.status = 'current' AND NOT EXISTS { (:Passage)-[:SUPERSEDES]->(p) }
  AND coalesce(p.kind, '') <> 'frontmatter'"""

SEEDED = "[" + ", ".join(f"'{k}'" for k in plain.UNPROMPTED_SKIP) + "]"     # the kinds the seed rule marks


# The queries the engine's store runs. They are Banana's own, so nothing in the engine's
# defaults (which name another agent's labels) is ever used. $tz and $engram_agent are filled in
# by EngineClient. Engram constituents are deliberately not read here: the engram is read alone.
def passage_query(own: bool) -> str:
    """The notes the store holds. own=True leaves the seeded notes out, so they take no part in the vote."""
    seeded = f" AND NOT coalesce(p.kind, '') IN {SEEDED}" if own else ""
    return f"""MATCH (p:Passage)
WHERE {CURRENT} AND p.happened_end IS NOT NULL{seeded}
WITH p, datetime({{datetime: localdatetime(p.happened_end), timezone: $tz}}) AS t
RETURN elementId(p) AS eid, coalesce(p.agent, 'notes') AS actor,
       coalesce(p.title, '') AS head, coalesce(p.text, '') AS body,
       toString(datetime({{datetime: t, timezone: 'UTC'}})) AS ts
ORDER BY ts"""


OWN_PASSAGE_QUERY = passage_query(own=True)      # the assistant's own notes: the vote, by default
PASSAGE_QUERY = passage_query(own=False)         # every note: when the seed is asked for by name

ENGRAM_QUERY = """MATCH (e:Engram {agent: $engram_agent})
WHERE e.ts IS NOT NULL AND NOT EXISTS { (:Engram)-[:SUPERSEDES]->(e) }
RETURN elementId(e) AS eid, $engram_agent AS actor, coalesce(e.title, e.name, '') AS head,
       coalesce(e.motion_towards, '') AS body, e.ts AS ts
ORDER BY ts"""

P_FIELDS = """elementId(p) AS eid, p.id AS id, coalesce(p.title, '') AS title, p.text AS text,
       p.source_file AS f, p.happened_start AS hs, p.happened_end AS he, p.happened_kind AS kind,
       p.happened_basis AS basis, p.written_by AS wb, p.refers_to AS refers, p.kind AS nkind,
       coalesce(p.version, 1) AS version"""

Q_DENSE = f"""
CALL db.index.vector.queryNodes('passage_embedding', $k, $v) YIELD node AS p, score
WHERE {CURRENT}
RETURN elementId(p) AS eid, score, coalesce(p.kind, '') AS nkind
"""

# Every seeded note in the index (current or not), to widen the meaning search by as many, and
# the current ones, which alone are enough to answer a question.
Q_SEEDED_N = f"""
MATCH (p:Passage) WHERE coalesce(p.kind, '') IN {SEEDED}
RETURN count(p) AS n, sum(CASE WHEN {CURRENT} THEN 1 ELSE 0 END) AS current
"""

Q_DETAIL = f"""
MATCH (p:Passage) WHERE elementId(p) IN $eids
OPTIONAL MATCH (p)-[:MEMBER_OF]->(v:PassageVista)-[:IN_LATTICE]->{LATTICE}
RETURN {P_FIELDS}, v.id AS vid, v.member_count AS vn, v.time_start AS vts, v.time_end AS vte
"""

Q_BLOB = f"""
MATCH (p:Passage)-[m:MEMBER_OF]->(v:PassageVista) WHERE v.id IN $vids AND {CURRENT}
RETURN v.id AS vid, {P_FIELDS}, p.embedding AS emb, m.weight AS weight
"""

Q_SLICE_KNOWN = f"""
MATCH (p:Passage)
WHERE {CURRENT} AND p.happened_kind IN ['stated', 'inferred'] AND p.happened_start < $b AND p.happened_end > $a
RETURN {P_FIELDS} ORDER BY p.happened_start, p.id
"""

Q_SLICE_UNKNOWN = f"""
MATCH (p:Passage)
WHERE {CURRENT} AND coalesce(p.happened_kind, 'unknown') = 'unknown' AND p.written_by >= $a AND p.written_by < $b
RETURN {P_FIELDS} ORDER BY p.written_by, p.id
"""

Q_SLICE_OTHER = {
    "engram": """MATCH (e:Engram {agent: $engram_agent})
                 WHERE e.ts >= $ua AND e.ts < $ub
                 RETURN coalesce(e.title, e.name, '') AS head, 'v' + toString(coalesce(e.version, 1)) AS actor,
                        e.ts AS ts ORDER BY ts""",
    "diary": """MATCH (d:DiaryEntry) WITH d, coalesce(d.ts, toString(d.timestamp)) AS ts
                WHERE ts >= $ua AND ts < $ub
                RETURN coalesce(d.action, '') AS head, coalesce(d.kind, '') AS actor, ts ORDER BY ts""",
    "conversation": """MATCH (t:ConversationTurn) WITH t, coalesce(t.ts, toString(t.timestamp)) AS ts
                       WHERE ts >= $ua AND ts < $ub AND t.role = 'user'
                       RETURN coalesce(t.content, '') AS head, 'said' AS actor, ts ORDER BY ts""",
}

Q_BACK = """
MATCH (p:Passage) WHERE elementId(p) IN $eids
OPTIONAL MATCH (p)-[:SUPERSEDES*1..12]->(old:Passage)
WITH p, old ORDER BY coalesce(old.version, 1) DESC
RETURN elementId(p) AS eid,
       [o IN collect(old) | {title: coalesce(o.title, ''), id: o.id, version: coalesce(o.version, 1),
                             text: o.text, replaced: toString(o.superseded_at)}] AS olds
"""

Q_ENGRAM_HEADS = """
UNWIND $eids AS hid
MATCH (h:Passage) WHERE elementId(h) = hid
MATCH (h)-[:SUPERSEDES*0..12]->(:Passage)<-[:DERIVED_FROM]-(e0:Engram {agent: $engram_agent})
MATCH (e:Engram {agent: $engram_agent})-[:SUPERSEDES*0..20]->(e0)
WHERE NOT EXISTS { (:Engram)-[:SUPERSEDES]->(e) }
RETURN DISTINCT hid, elementId(e) AS eid, coalesce(e.title, e.name) AS title, coalesce(e.motion_towards, '') AS text,
       e.ts AS ts, e.discussion_start AS start, coalesce(e.version, 1) AS v, toString(e.timestamp) AS composed,
       e.name AS name
"""

Q_ENGRAM_BY_EID = """
MATCH (e:Engram) WHERE elementId(e) IN $eids
RETURN elementId(e) AS eid, coalesce(e.title, e.name) AS title, coalesce(e.motion_towards, '') AS text,
       e.ts AS ts, e.discussion_start AS start, coalesce(e.version, 1) AS v, toString(e.timestamp) AS composed,
       e.name AS name
"""

Q_ENGRAM_VERSIONS = """
MATCH (h:Engram) WHERE elementId(h) = $eid
MATCH (h)-[:SUPERSEDES*0..20]->(e:Engram)
RETURN elementId(e) AS eid, coalesce(e.version, 1) AS v, coalesce(e.title, e.name) AS title,
       coalesce(e.motion_towards, '') AS text, e.ts AS ts, toString(e.timestamp) AS composed
ORDER BY v DESC
"""

Q_ENGRAM_NODES = """
MATCH (e:Engram) WHERE elementId(e) = $eid
MATCH (e)-[r:DERIVED_FROM]->(n)
OPTIONAL MATCH (cur:Passage {status: 'current'})-[:SUPERSEDES*0..12]->(n)
WITH r, n, head(collect(cur)) AS cur
RETURN head(labels(n)) AS label, coalesce(r.role, '') AS role, elementId(coalesce(cur, n)) AS eid,
       coalesce(cur.id, n.id) AS id, coalesce(cur.title, n.title, '') AS title,
       coalesce(cur.source_file, n.source_file) AS f,
       coalesce(cur.happened_start, n.happened_start) AS hs, coalesce(cur.happened_end, n.happened_end) AS he,
       coalesce(cur.happened_kind, n.happened_kind) AS kind, coalesce(cur.happened_basis, n.happened_basis) AS basis,
       coalesce(cur.written_by, n.written_by) AS wb, coalesce(cur.refers_to, n.refers_to) AS refers,
       coalesce(cur.kind, n.kind) AS nkind, coalesce(n.speaker, n.role, '') AS speaker,
       coalesce(n.ts, toString(n.timestamp)) AS ts, left(coalesce(n.content, cur.text, n.text, ''), 6000) AS text
"""

Q_STATE = f"""
OPTIONAL MATCH (p:Passage) WHERE {CURRENT}
WITH count(p) AS notes
OPTIONAL MATCH (e:Engram {{agent: $engram_agent}})
WITH notes, count(e) AS engrams
OPTIONAL MATCH (lat{LATTICE[1:]}
RETURN notes, engrams, count(lat) AS lattices
"""

EMPTY = "The memory is empty so far: there is nothing to recall yet."


class Recall4DError(RuntimeError):
    pass


# ---------------------------------------------------------------------------- time
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def now_local():
    return config.now().replace(tzinfo=None, microsecond=0)


def parse(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s))
    except ValueError:
        return None


def parse_utc(s):
    """A UTC (or offset) ISO string from the graph -> naive local wall-clock time."""
    if not s:
        return None
    s = re.sub(r"\[.*\]$", "", str(s))
    s = re.sub(r"(\.\d{6})\d+", r"\1", s).replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return config.from_utc(d)


def iso(d):
    return d.isoformat(timespec="seconds") if d else None


def utc_iso(d):
    return config.to_utc(d).strftime("%Y-%m-%dT%H:%M:%S")


def h24(h, ampm):
    h = int(h)
    if ampm == "pm" and h < 12:
        h += 12
    if ampm == "am" and h == 12:
        h = 0
    return h


def parse_window(s, now):
    """A window of local time: (start, end)."""
    s = re.sub(r"\s+", " ", s.strip().lower())
    today = now.replace(hour=0, minute=0, second=0)
    one = dt.timedelta(days=1)
    bad = Recall4DError(f"Could not read the window '{s}'. Try: today, yesterday, \"3 Dec\", \"Nov 2026\", "
                        "2026-11-20, 2026-11-20..2026-11-26 or \"last week\".")
    try:
        m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}) ?\.\. ?(\d{4}-\d{2}-\d{2})", s)
        if m:
            return dt.datetime.fromisoformat(m[1]), dt.datetime.fromisoformat(m[2]) + one
        if s == "last week":
            return today - 7 * one, today + one
        m = re.fullmatch(r"(\d{4})-(\d{2})", s)
        if m:
            a = dt.datetime(int(m[1]), int(m[2]), 1)
            return a, (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        m = re.fullmatch(r"(\d{4})", s)
        if m:
            return dt.datetime(int(m[1]), 1, 1), dt.datetime(int(m[1]) + 1, 1, 1)
        m = re.fullmatch(r"([a-z]{3})[a-z]* (\d{4})", s)
        if m and m[1] in MONTHS:
            a = dt.datetime(int(m[2]), MONTHS[m[1]], 1)
            return a, (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        base, rest = None, s
        if s.startswith("yesterday"):
            base, rest = today - one, s[9:]
        elif s.startswith("today"):
            base, rest = today, s[5:]
        else:
            m = re.match(r"(\d{4}-\d{2}-\d{2})(.*)$", s)
            if m:
                base, rest = dt.datetime.fromisoformat(m[1]), m[2]
            else:
                m = re.match(r"(\d{1,2}) ([a-z]{3})[a-z]*\.?(?: (\d{4}))?(.*)$", s)
                if m and m[2] in MONTHS:
                    base = dt.datetime(int(m[3]) if m[3] else now.year, MONTHS[m[2]], int(m[1]))
                    if base > now and not m[3]:
                        base = base.replace(year=base.year - 1)
                    rest = m[4]
        if base is None:
            raise bad
        rest = re.sub(r"^(at|from) ", "", rest.strip())
        if not rest:
            return base, base + one
        t = r"(\d{1,2})(?::(\d{2}))? ?(am|pm)?"
        m = re.fullmatch(t + r" ?(?:-|to) ?" + t, rest)
        if m:
            return (base.replace(hour=h24(m[1], m[3] or m[6]), minute=int(m[2] or 0)),
                    base.replace(hour=h24(m[4], m[6]), minute=int(m[5] or 0)))
        m = re.fullmatch(t, rest)
        if m:
            at = base.replace(hour=h24(m[1], m[3]), minute=int(m[2] or 0))
            return at - dt.timedelta(hours=1), at + dt.timedelta(hours=1)       # "at 6 pm": the hour either side
    except ValueError:
        pass
    raise bad


def fmt(t, with_time=None):
    if t is None:
        return "?"
    if with_time is None:
        with_time = (t.hour, t.minute, t.second) != (0, 0, 0)
    return f"{t.day} {t:%b %Y}" + (f" {t:%H:%M}" if with_time else "")


def ago(t, now):
    if t is None:
        return "age unknown"
    s = (now - t).total_seconds()
    if s < 0:
        return "ahead of now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    d = int(s // 86400)
    return f"{d} days ago" if d < 60 else f"{d // 30} months ago"


def days_ago(t, now):
    """Age at the grain of a date: today, yesterday, or days."""
    d = (now.date() - t.date()).days
    if d < 0:
        return "ahead of now"
    return "today" if d == 0 else "yesterday" if d == 1 else f"{d} days ago" if d < 60 else f"{d // 30} months ago"


def fmt_range(a, b):
    if b - a == dt.timedelta(days=1) and (a.hour, a.minute) == (0, 0):
        return fmt(a, False)
    if a.date() == b.date():
        return f"{fmt(a, True)}-{b:%H:%M}"
    return f"{fmt(a)} to {fmt(b)}"


# ---------------------------------------------------------------------------- items
def note_item(r):
    x = dict(r)
    x["type"] = "note"
    for k in ("hs", "he", "wb", "refers", "vts", "vte"):
        x[k] = parse(r.get(k))
    x["kind"] = r.get("kind") or "unknown"
    return x


def engram_item(e):
    head, _, body = e.content.partition("\n\n")
    return dict(type="engram", title=head.strip(), text=body.strip(), actor=e.actor,
                ts=parse_utc(e.timestamp), eid=e.metadata.get("brain_element_id"))


def layers_of(x):
    if x["type"] == "note":
        return {"notes", "note", x.get("nkind") or "fact"}
    return {x["type"], x["type"] + "s"}


def in_layers(x, layers):
    return not layers or bool(layers_of(x) & set(layers))


def answers(items, layers=None):
    """The hits that may answer a question. A session summary is a log of a session: it repeats
    what was decided, so it would stand in front of the engram that settled it, and its "open"
    items go stale. It is left out of ask, back and the feeder unless asked for by name
    (--layer summary). The wake text, slice and plain recall still show summaries."""
    if layers and "summary" in layers:
        return items
    return [x for x in items if not (x["type"] == "note" and x.get("nkind") == "summary")]


def event_id(eid):
    """The engine's id for a note, from its id in the graph."""
    return f"brain-passage-{eid}"


def asks_seeded(layers) -> bool:
    """Seeded notes asked for by name (--layer foundation): then they are in the vote like any other note."""
    return bool(layers and set(layers) & set(plain.UNPROMPTED_SKIP))


def admit(gc, items, arm, layers=None, keep=None):
    """The seed rule in 4D. The vote ranks the assistant's own notes only, so a seeded principle
    cannot move one of them. Afterwards a principle is admitted by the rule plain recall uses: only
    when it is the nearest hit in meaning, or within plain.FOUNDATION_MARGIN of it. It then stands
    behind every note of the assistant's own that is at least as near in meaning, so the nearest
    of all leads. keep: the filter the other hits passed (--layer, --when). Asked for by name
    (--layer foundation), the principles were in the vote already, and nothing is added."""
    if asks_seeded(layers) or not getattr(arm, "seeded", None):
        return items
    detail = {r["eid"]: r for r in gc.run(Q_DETAIL, {"eids": [r["eid"] for r in arm.seeded]})}
    seeded = []
    for r in arm.seeded:
        if r["eid"] in detail:
            x = note_item(detail[r["eid"]])
            x["event_id"], x["seeded"] = event_id(r["eid"]), True
            if keep is None or keep(x):
                seeded.append(x)
    score = lambda x: arm.scores.get(x.get("event_id"), 0.0)
    best = max((score(x) for x in items + seeded), default=0.0)
    at = defaultdict(list)
    for s in seeded:
        if score(s) >= best - plain.FOUNDATION_MARGIN:
            at[max((n for n, x in enumerate(items, 1) if score(x) >= score(s)), default=0)].append(s)
    if not at:
        return items
    out = []
    for n in range(len(items) + 1):
        out += sorted(at.get(n, ()), key=lambda s: -score(s))
        out += items[n:n + 1]
    return out


def in_window(x, window, unknown):
    if window is None:
        return True
    a, b = window
    if x["type"] == "note":
        if x["kind"] == "unknown" or x["hs"] is None:
            return unknown and x["wb"] is not None and a <= x["wb"] < b
        return x["hs"] < b and (x["he"] or x["hs"]) > a
    return x.get("ts") is not None and a <= x["ts"] < b


def provably_after(m, x):
    """m happened after x was over: m's start is after x's end, or after x was written."""
    if m["kind"] not in ("stated", "inferred") or m["hs"] is None:
        return False
    bound = x["he"] if x["kind"] in ("stated", "inferred") and x["he"] else x["wb"]
    return bound is not None and m["hs"] > bound


def latest_key(m):
    """Known times beat unknown ones: a note with no date never poses as the latest."""
    known = m["kind"] in ("stated", "inferred") and m["hs"] is not None
    return (1, m["hs"]) if known else (0, m["wb"] or dt.datetime.min)


def when_short(x):
    if x["type"] == "note":
        if x["kind"] in ("stated", "inferred") and x["hs"]:
            return f"{fmt(x['hs'])}, {x['kind']}"
        return f"not after {fmt(x['he'] or x['wb'], False)}"
    return fmt(x.get("ts"), True)


def when_line(x, now):
    if x["type"] == "note":
        if x["kind"] in ("stated", "inferred") and x["hs"]:
            hs, he = x["hs"], x["he"] or x["hs"]
            if he - hs <= dt.timedelta(minutes=2):
                rng = fmt(hs, True)
            elif (hs.hour, hs.minute) == (0, 0) and he <= hs + dt.timedelta(days=1):
                rng = fmt(hs, False)
            else:
                rng = f"{fmt(hs)} to {fmt(he)}"
            age = ago(hs, now) if (hs.hour, hs.minute) != (0, 0) else days_ago(hs, now)
            s = f"happened {rng} ({x['kind']}: {x.get('basis') or ''}) · {age}"
        else:
            s = f"happened: not after {fmt(x['he'] or x['wb'])} (unknown) · at least {ago(x['he'] or x['wb'], now)}"
            if x.get("refers"):
                s += f" · names {fmt(x['refers'], False)}, after its writing"
        return s + f" · written {fmt(x['wb'])}"
    return f"{x['type']} settled {fmt(x.get('ts'), True)} · {ago(x.get('ts'), now)}"


def snip(text, n):
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " ..."


def dot(a, b):
    return sum(x * y for x, y in zip(a, b)) if a and b else 0.0


# ---------------------------------------------------------------------------- the engine
class EngineClient:
    """What the engine's store is handed in place of the client: it can only read, and every
    query gets the two fixed parameters Banana's own queries use."""

    def __init__(self, client):
        self.client = client
        self.params = {"tz": config.tz_name(), "engram_agent": config.engram_agent()}

    def run(self, query, parameters=None):
        return self.client.run(query, {**self.params, **(parameters or {})}, read_only=True)


class NoDense:
    """An empty dense arm. The engine's word backend is always built with this passed in, so the
    engine never goes looking for an embedding service of its own, whatever keys are in the
    environment."""
    qvec = None

    def query(self, query, **_):
        return types.SimpleNamespace(evidence=())


class NoWords:
    """An empty word arm, for a memory that holds seeded notes and none of the assistant's own yet."""

    def query(self, query, **_):
        return types.SimpleNamespace(evidence=())


class OwnDense:
    """The meaning arm: the question's nearest notes, by Banana's own embedder on this computer
    and the graph's vector index. Only the assistant's own notes go to the vote. With own=True
    (the default) the seeded notes found near the question are set aside in .seeded, with their
    scores, for the seed rule (admit), and the search is widened by room, the number of seeded
    notes in the index, so that the vote gets as many of its own notes as it would without them."""

    def __init__(self, gc, store, timeout=60.0, own=True, room=0):
        self.gc, self.store, self.timeout, self.qvec, self.scores = gc, store, timeout, None, {}
        self.own, self.room, self.seeded = own, room, []

    def query(self, query, *, seed_event_ids=(), limit=40, wave_hops=4):
        self.scores, self.seeded = {}, []          # this question's alone
        self.qvec = embed.embed([query], embed.QUERY_PREFIX, timeout=self.timeout)[0]
        rows = self.gc.run(Q_DENSE, {"k": max(limit * 2, 40) + self.room, "v": self.qvec})
        if self.own:
            self.seeded = [r for r in rows if r["nkind"] in plain.UNPROMPTED_SKIP]
            rows = [r for r in rows if r["nkind"] not in plain.UNPROMPTED_SKIP]
            self.scores.update((event_id(r["eid"]), r["score"]) for r in self.seeded)
        ev = []
        for r in sorted(rows, key=lambda r: -r["score"])[:max(limit, 1)]:
            e = self.store.get(event_id(r["eid"]))
            if e is not None:
                ev.append(types.SimpleNamespace(event=e, score=r["score"]))
                self.scores[e.id] = r["score"]
        return types.SimpleNamespace(evidence=tuple(ev))


def engine(client, timeout=60.0, seeded=False):
    """The engine's store and word arms over Banana's own queries, and Banana's own meaning arm.
    The store holds the assistant's own notes and engrams, so the seeded notes take no part in the
    vote; admit applies the seed rule afterwards. seeded=True, for --layer foundation, puts them in
    the vote like any other note."""
    try:
        from willow_substrate.backends.brain import BrainEventStore, BrainEventStoreConfig
        from willow_substrate.backends.hybrid import HybridRecallBackend
    except Exception as e:      # ImportError, or a SyntaxError on a Python older than the engine needs
        raise Recall4DError(
            "The 4D layer is not installed: the recall engine (willow-substrate) could not be imported "
            f"({type(e).__name__}: {e}). It needs Python 3.10 or newer. Run install.sh again, and check with: "
            "banana doctor. Plain recall still works: banana recall \"question\"") from e
    gc = EngineClient(client)
    store = BrainEventStore(gc, config=BrainEventStoreConfig(
        queries={"passage": PASSAGE_QUERY if seeded else OWN_PASSAGE_QUERY, "composed_engram": ENGRAM_QUERY}))
    try:
        empty = store.count() == 0
    except RuntimeError as e:      # the engine wraps a failed read
        raise Recall4DError(f"4D recall could not read the memory: {e}") from e
    have = {"n": 0, "current": 0} if seeded else gc.run(Q_SEEDED_N)[0]
    if empty and not have["current"]:
        return gc, store, None, None
    words = NoWords() if empty else HybridRecallBackend(store, dense=NoDense(), use_boot_aware_readout=True)
    return gc, store, words, OwnDense(gc, store, timeout, own=not seeded, room=have["n"])


def fused(store, words, arm, question, wide, w_words=W_WORDS):
    """One ranking from two votes: meaning and words, by weighted reciprocal rank."""
    try:
        m_ids = [ev.event.id for ev in arm.query(question, limit=wide).evidence]
        note = ""
    except embed.EmbedError as e:
        m_ids, note = [], f"(The embedder is not answering, so this is by words only. {e})"
        w_words = w_words or 1.0
    w_ids = [ev.event.id for ev in words.query(question, limit=wide).evidence] if w_words else []
    score = defaultdict(float)
    for r, i in enumerate(m_ids, 1):
        score[i] += W_MEANING / (K_RRF + r)
    for r, i in enumerate(w_ids, 1):
        score[i] += w_words / (K_RRF + r)
    return [store.get(i) for i in sorted(score, key=lambda i: -score[i])], note


def enrich(gc, events):
    pe = [e.metadata.get("brain_element_id") for e in events if e.kind == "passage"]
    det = {r["eid"]: r for r in (gc.run(Q_DETAIL, {"eids": pe}) if pe else [])}
    out = []
    for e in events:
        if e.kind == "passage":
            r = det.get(e.metadata.get("brain_element_id"))
            if r:
                x = note_item(r)
                x["event_id"] = e.id
                out.append(x)
        else:
            out.append(engram_item(e))
    return out


def engram_heads(gc, eids):
    """The newest engram in each chain that settles any of these notes (or an earlier version of one)."""
    out = defaultdict(list)
    eids = sorted({e for e in eids if e})
    for r in (gc.run(Q_ENGRAM_HEADS, {"eids": eids}) if eids else []):
        out[r["hid"]].append(dict(r))
    return out


def engram_nodes(gc, eid):
    """What one engram settles: its notes (as they read now) and conversation turns, each with a time."""
    from .engram import clean
    out = []
    for r in gc.run(Q_ENGRAM_NODES, {"eid": eid}):
        if r["label"] == "Passage":
            x = note_item(r)
            known = x["kind"] in ("stated", "inferred") and x["hs"]
            x["t"] = x["hs"] if known else (x["wb"] or dt.datetime.min)
        else:
            x = dict(type="turn", eid=r["eid"], t=parse_utc(r["ts"]) or dt.datetime.min,
                     speaker=r["speaker"] or "turn", text=clean(r["text"], 110))
        out.append(x)
    out.sort(key=lambda x: (x["t"], x["type"] == "turn"), reverse=True)
    return out


def resolve(gc, items, qvec, limit, loose=False):
    """Group hits by Vista blob. In each group the engram that settles its best hit leads, read
    alone; otherwise the best hit leads and its blob-mates stand behind it.

    loose=True is the looser rule this was adapted from, kept so that eval can measure it: a
    later blob-mate that the question also found leads in place of the best hit, and an engram
    is reached through any blob-mate. It suits a store where a restatement is just another
    note. Here a restatement is written with supersede, so the notes in a blob are different
    facts on one theme, and a later one is not a better answer for being later.
    """
    groups, by_vid = [], {}
    # A principle admitted by the seed rule (admit) is grouped apart from the assistant's own
    # notes, does not count as found, and gets an engram only after them, so it never takes
    # over one of their groups.
    found = {x["eid"] for x in [x for x in items if not x.get("seeded")][:FOUND_TOP] if x.get("eid")}
    for x in items:
        vid = x.get("vid") if (x.get("vn") or 1) > 1 else None
        key = (vid, bool(x.get("seeded")))
        if vid and key in by_vid:
            by_vid[key]["hits"].append(x)
            continue
        g = {"vid": vid, "hits": [x], "seeded": bool(x.get("seeded"))}
        if vid:
            by_vid[key] = g
        groups.append(g)
    n = 0                    # room for groups that fold under one engram: twice the limit of the
    for i, g in enumerate(groups):         # assistant's own, and any principles among them
        n += not g["seeded"]
        if n > limit * 2:
            groups = groups[:i]
            break
    live = {g["vid"] for g in groups if g["vid"]}
    if live:
        members = defaultdict(list)
        for r in gc.run(Q_BLOB, {"vids": sorted(live)}):
            m = note_item(r)
            m["cos"] = dot(qvec, r["emb"])
            members[r["vid"]].append(m)
        for g in groups:
            ms = members.get(g["vid"]) or []
            g["members"] = ms
            top = g["hits"][0]
            mine = next((m for m in ms if m["eid"] == top["eid"]), None)
            if mine is None or not qvec or not loose:
                continue
            later = [m for m in ms if m["eid"] != top["eid"] and m["eid"] in found and provably_after(m, top)]
            if later:
                lead = max(later, key=latest_key)
                g["lead"] = next((h for h in g["hits"] if h["eid"] == lead["eid"]), None) or {**top, **lead}
    for g in groups:
        g.setdefault("lead", g["hits"][0])
        g.setdefault("members", [])
    # the engram at the apex of the discussion is the working answer: the newest in its chain,
    # and where two chains meet, the one that settled latest
    heads = engram_heads(gc, [x.get("eid") for g in groups for x in g["hits"] + g["members"]
                              if x["type"] == "note"])
    own = [g["hits"][0]["eid"] for g in groups if g["hits"][0]["type"] == "engram"]
    direct = {r["eid"]: dict(r) for r in (gc.run(Q_ENGRAM_BY_EID, {"eids": own}) if own else [])}
    used, kept = set(), set()
    for g in [g for g in groups if not g["seeded"]] + [g for g in groups if g["seeded"]]:
        top = g["hits"][0]
        if top["type"] == "engram":                       # the question found the engram by its own words
            if top["eid"] in used or top["eid"] not in direct:
                continue
            g["engram"] = direct[top["eid"]]
        else:
            reach = g["hits"] + g["members"] if loose else [top]
            cands = [h for x in reach for h in heads.get(x.get("eid"), [])]
            if cands:
                best = max(cands, key=lambda h: h["ts"] or "")
                if best["eid"] in used:                   # already leading an earlier group: fold this one in
                    continue
                g["engram"] = best
        if g.get("engram"):
            used.add(g["engram"]["eid"])
        kept.add(id(g))
    return [g for g in groups if id(g) in kept][:limit]


def group_titles(gc, g) -> set:
    """Every title a group answers with: its lead, and under an engram the notes it settles."""
    titles = {g["lead"].get("title") or ""}
    if g.get("engram"):
        titles |= {n["title"] for n in engram_nodes(gc, g["engram"]["eid"]) if n["type"] == "note"}
        titles |= {g["hits"][0].get("title") or ""}
    return titles


def render(gc, groups, a, now, out):
    shown = 0
    for i, g in enumerate(groups, 1):
        x, top = g["lead"], g["hits"][0]
        if g.get("engram"):
            e = g["engram"]
            settled, composed = parse_utc(e["ts"]), parse_utc(e["composed"])
            nodes = engram_nodes(gc, e["eid"])
            under = {n["eid"] for n in nodes}
            ps = [n for n in nodes if n["type"] != "turn"]
            turns = len(nodes) - len(ps)
            lines = [f"{i}. # {e['title']}   [engram {e['name']} v{e['v']}: the working answer, read alone]",
                     f"   settled {fmt(settled, True)} · {ago(settled, now)} · composed {fmt(composed, True)}"
                     + (f" · the discussion ran from {fmt(parse(e['start']), True)}" if e.get("start") else ""),
                     "   " + (e["text"] if a.text else snip(e["text"], 700)).replace("\n", "\n   ")]
            if top.get("type") == "note":
                lines.append(f"   matched your words: {top['title']} ({when_short(top)})")
            lines.append(f"   under it: {len(ps)} note{'' if len(ps) == 1 else 's'} and {turns} conversation "
                         f"turn{'' if turns == 1 else 's'}, newest first: "
                         + " | ".join(f"{snip(n['title'], 40)} ({when_short(n)})" for n in ps[:4])
                         + (" ..." if len(ps) > 4 else "") + "   (banana 4d back walks them)")
            near = [m for m in g["members"] if m["eid"] not in under]
            if near:
                lines.append("   near it in meaning, not under it: "
                             + " | ".join(f"{snip(m['title'], 44)} ({when_short(m)})" for m in near[:4]))
        else:
            lines = [f"{i}. o {x['title'] or '(untitled)'}   [{x.get('nkind') or 'note'}"
                     + (f", version {x['version']}" if (x.get("version") or 1) > 1 else "") + f"]  id {x['id']}",
                     f"   {when_line(x, now)}"]
            if g["vid"] and len(g["members"]) > 1:
                lines.append(f"   Vista: a blob of {len(g['members'])} notes, "
                             f"{fmt(x.get('vts'), False)} to {fmt(x.get('vte'), False)}")
            lines.append("   " + (x["text"] if a.text else snip(x["text"], 600)).replace("\n", "\n   "))
            if top["eid"] != x["eid"]:
                lines.append(f"   matched your words: {top['title']} ({when_short(top)})")
            rest = sorted((m for m in g["members"] if m["eid"] != x["eid"]), key=latest_key, reverse=True)
            if rest and a.discussion:
                for m in rest:
                    lines.append(f"   - behind it ({when_short(m)}): {snip(m['text'], 400)}")
            elif rest:
                lines.append("   behind it: " + " | ".join(f"{snip(m['title'], 50)} ({when_short(m)})" for m in rest[:5])
                             + (f" | +{len(rest) - 5} more" if len(rest) > 5 else ""))
        block = "\n".join(lines)
        shown += len(block)
        out.append(block)
    return shown


def state(client) -> dict:
    return client.run(Q_STATE, {"engram_agent": config.engram_agent()}, read_only=True)[0]


def state_line(st: dict) -> str:
    bits = []
    if not st["lattices"]:
        bits.append("no Vista lattice yet, so notes are not grouped")
    if not st["engrams"]:
        bits.append("no engram composed yet, so the notes themselves lead")
    return ("(" + "; ".join(bits) + ")") if bits else ""


# ---------------------------------------------------------------------------- commands
def cmd_ask(client, a) -> str:
    t0, now = time.time(), now_local()
    head = f'4d recall: "{a.question}"'
    gc, store, words, arm = engine(client, seeded=asks_seeded(a.layer))
    if words is None:
        return f"{head}\n\n{EMPTY}"
    window = parse_window(a.when, now) if a.when else None
    if window:
        head += f"   [when: {fmt_range(*window)}]"
    wide = max(a.limit * 8, 60) if window or a.layer else max(a.limit * 5, 40)
    events, note = fused(store, words, arm, a.question, wide)
    keep = lambda x: in_layers(x, a.layer) and in_window(x, window, a.unknown)
    items = [x for x in enrich(gc, events) if keep(x)]
    groups = resolve(gc, admit(gc, answers(items, a.layer), arm, a.layer, keep), arm.qvec, a.limit)
    out = []
    chars = render(gc, groups, a, now, out)
    if not groups:
        out.append("Nothing found" + (" in that window (try --unknown for notes with no date)." if window else "."))
    tail = [s for s in (note, state_line(state(client))) if s]
    tail.append(f"read: about {chars // 4:,} tokens · {time.time() - t0:.1f} s")
    return head + "\n\n" + "\n\n".join(out) + "\n\n" + "\n".join(tail)


def cmd_back(client, a) -> str:
    """New information reopens a question: the working answer, then back through what came before."""
    now = now_local()
    head = f'back through time: "{a.question}"'
    gc, store, words, arm = engine(client, seeded=asks_seeded(a.layer))
    if words is None:
        return f"{head}\n\n{EMPTY}"
    events, note = fused(store, words, arm, a.question, 40)
    groups = resolve(gc, admit(gc, answers(enrich(gc, events), a.layer), arm, a.layer), arm.qvec, 1)
    if not groups:
        return f"{head}\n\nNothing found."
    g = groups[0]
    lines = [head, ""] + ([note] if note else [])
    if g.get("engram"):
        return "\n".join(lines + walk_engram(gc, g, now))
    lead = g["lead"]
    rest = sorted((m for m in g["members"] if m["eid"] != lead["eid"]), key=latest_key, reverse=True)
    extra = {r["eid"]: r for r in gc.run(Q_BACK, {"eids": [lead["eid"]] + [m["eid"] for m in rest]})}

    def behind(m, pad):
        for o in (extra.get(m["eid"]) or {}).get("olds") or []:
            lines.append(f"{pad}earlier, version {o['version']}, replaced {fmt(parse_utc(o['replaced']), True)}: "
                         f"{snip(o['text'], 200)}")

    lines.append(f"working answer (no engram is composed for this yet), the latest note: {lead['title']}   id {lead['id']}")
    lines.append(f"  {when_line(lead, now)}")
    lines.append(f"  {snip(lead['text'], 400)}")
    behind(lead, "  ")
    if rest:
        lines.append("")
        lines.append("then back through what sits with it on the meaning map, newest first:")
        for m in rest:
            lines.append(f"  {when_short(m):30} {snip(m['title'], 60)}   id {m['id']}")
            behind(m, "      ")
    else:
        lines.append("")
        lines.append("nothing else sits with it yet: " + (state_line(state(client)) or "it is alone in its blob"))
    return "\n".join(lines)


def walk_engram(gc, g, now) -> list:
    """The latest engram, what it settles (newest first), then the engram it replaced, and down the chain."""
    versions = gc.run(Q_ENGRAM_VERSIONS, {"eid": g["engram"]["eid"]})
    lines, under = [], set()
    for k, e in enumerate(versions):
        settled = parse_utc(e["ts"])
        if k == 0:
            lines.append(f"working answer, the latest engram: {e['title']} (v{e['v']}, settled {fmt(settled, True)}, "
                         f"{ago(settled, now)})")
            lines.append("  " + snip(e["text"], 1400))
        else:
            lines.append("")
            lines.append(f"the engram it replaced: {e['title']} (v{e['v']}, settled {fmt(settled, True)})")
            lines.append("  " + snip(e["text"], 500))
        lines.append("  what it settles, newest first:")
        for n in engram_nodes(gc, e["eid"]):
            under.add(n["eid"])
            if n["type"] == "turn":
                lines.append(f"    {fmt(n['t'], True):22} {n['speaker']} said: {n['text']}")
            else:
                lines.append(f"    {when_short(n):22} {snip(n['title'], 60)}   id {n['id']}")
    if len(versions) == 1:
        lines.append("")
        lines.append("  the first engram in its chain: nothing earlier was settled")
    near = sorted((m for m in g["members"] if m["eid"] not in under), key=latest_key, reverse=True)
    if near:
        lines.append("")
        lines.append("near it in meaning, not under it (newest first):")
        for m in near:
            lines.append(f"    {when_short(m):22} {snip(m['title'], 60)}   id {m['id']}")
    return lines


def cmd_slice(client, a) -> str:
    now = now_local()
    lo, hi = parse_window(a.window, now)
    layers = set(a.layer or [])
    params = {"engram_agent": config.engram_agent()}
    rows = []
    other = {"diary", "conversation", "engram"}
    if not layers or layers - other - {x + "s" for x in other}:
        for r in client.run(Q_SLICE_KNOWN, {"a": iso(lo), "b": iso(hi)}, read_only=True):
            x = note_item(r)
            if in_layers(x, a.layer):
                rows.append((x["hs"] if x["hs"] >= lo else lo, x))
    unknown = [note_item(r) for r in client.run(Q_SLICE_UNKNOWN, {"a": iso(lo), "b": iso(hi)}, read_only=True)]
    unknown = [x for x in unknown if in_layers(x, a.layer)]
    short = hi - lo <= dt.timedelta(days=2)
    for layer in ["engram", "diary"] + (["conversation"] if short else []):
        if layers and layer not in layers and layer + "s" not in layers:
            continue
        for r in client.run(Q_SLICE_OTHER[layer], {"ua": utc_iso(lo), "ub": utc_iso(hi), **params}, read_only=True):
            t = parse_utc(r["ts"])
            if t:
                rows.append((t, dict(type=layer, title=r["head"], actor=r["actor"], ts=t)))
    rows.sort(key=lambda r: r[0])
    lines = [f"time slice: {fmt_range(lo, hi)} ({config.tz_label()})   {ago(hi, now) if hi < now else 'up to now'}", ""]
    day, cap = None, a.limit * 8
    for t, x in rows[:cap]:
        if t.date() != day:
            day = t.date()
            lines.append(f"{t:%a} {t.day} {t:%b %Y}")
        if x["type"] == "note":
            span = (x["he"] or x["hs"]) - x["hs"]
            clock = "day  " if span >= dt.timedelta(hours=12) else f"{t:%H:%M}"
            lines.append(f"  {clock}  {x['kind']:9} {snip(x['title'], 70)}   id {x['id']}")
        else:
            lines.append(f"  {t:%H:%M}  {x['type']:9} {snip(x['title'], 90)}" + (f"   [{x['actor']}]" if x["actor"] else ""))
    if len(rows) > cap:
        lines.append(f"  ... and {len(rows) - cap} more (narrow the window or pick a layer)")
    if unknown:
        lines.append("")
        lines.append(f"written in this window, time of happening unknown: {len(unknown)} "
                     f"note{'' if len(unknown) == 1 else 's'}" + ("" if a.unknown else " (--unknown lists them)"))
        if a.unknown:
            for x in unknown[:cap]:
                lines.append(f"  by {fmt(x['wb'], True)}  {snip(x['title'], 70)}   id {x['id']}")
    if not rows and not unknown:
        st = state(client)
        lines.append(EMPTY if not st["notes"] else "Nothing is dated in this window.")
    return "\n".join(lines)


def read_questions(path: str) -> list:
    out = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                q = json.loads(line)
                out.append({"question": str(q["question"]), "expected": [str(t) for t in q.get("expected_titles") or []]})
            except (ValueError, KeyError, TypeError):
                raise Recall4DError(f"{path}, line {n}: each line must be JSON with \"question\" and \"expected_titles\".")
    return out


def cmd_eval(client, a) -> str:
    """Measure: for questions with known answers, does each way of recalling find the right note?"""
    if not a.questions:
        return ("Give a questions file: banana 4d eval QUESTIONS.jsonl\n"
                "One JSON object per line: {\"question\": \"...\", \"expected_titles\": [\"a note title\", ...]}. "
                "An empty list means the memory cannot answer it.")
    qs = read_questions(a.questions)
    gc, store, words, arm = engine(client)
    if words is None:
        return f"eval: {len(qs)} questions read.\n\n{EMPTY} There is nothing to measure against."
    st = state(client)
    k = 5
    floor = float(config.get("BANANA_FEEDER_MIN_SCORE") or 0)
    names = ["plain meaning search (banana recall)", "words only (the engine: sparse + BM25)",
             f"4D fused (meaning {W_MEANING:g}, words {W_WORDS:g})", "4D lead (fused, grouped, engram first)",
             "4D lead, looser rule (a later blob-mate leads)"]
    score = {n: [0, 0] for n in names}
    misses = {n: [] for n in names}
    answerable = [q for q in qs if q["expected"]]
    quiet = {"plain": 0, "4D": 0}
    tops = []

    def mark(name, ranked, q):
        want = set(q["expected"])
        hit1 = bool(ranked[:1] and ranked[0] & want)
        hit5 = any(r & want for r in ranked[:k])
        score[name][0] += hit1
        score[name][1] += hit5
        if not hit5:
            misses[name].append(q["question"])

    for q in qs:
        text = q["question"]
        events, _ = fused(store, words, arm, text, 40)          # the vote: the assistant's own notes
        items = enrich(gc, events)
        if not q["expected"]:
            # would the feeders stay quiet? Neither ever feeds a seeded note
            fed = plain.by_meaning(client, text, k=3, skip=plain.UNPROMPTED_SKIP)
            groups = resolve(gc, items, arm.qvec, k)
            p_top = fed[0]["score"] if fed else 0.0
            f_top = arm.scores.get(groups[0]["hits"][0].get("event_id"), 0.0) if groups else 0.0
            quiet["plain"] += p_top < floor
            quiet["4D"] += f_top < floor
            tops.append((text, p_top, fed[0]["title"] if fed else "nothing"))
            continue
        shown = admit(gc, items, arm)                            # then the seed rule, as ask applies it
        rows = plain.uncrowd(plain.by_meaning(client, text, k * 3 + 10))[:k]     # as banana recall shows them
        mark(names[0], [{r["title"]} for r in rows], q)
        mark(names[1], [{x.get("title") or ""} for x in enrich(gc, [ev.event for ev in words.query(text, limit=k).evidence])], q)
        mark(names[2], [{x.get("title") or ""} for x in items[:k]], q)
        mark(names[3], [group_titles(gc, g) for g in resolve(gc, shown, arm.qvec, k)], q)
        mark(names[4], [group_titles(gc, g) for g in resolve(gc, shown, arm.qvec, k, loose=True)], q)

    n = len(answerable)
    lines = [f"eval: {len(qs)} questions over {st['notes']} current notes "
             f"({st['engrams']} engram{'' if st['engrams'] == 1 else 's'}, "
             f"{'a Vista lattice' if st['lattices'] else 'no Vista lattice'}).",
             f"{n} have an answer in the memory; {len(qs) - n} do not.", ""]
    if n:
        lines.append(f"  {'way of recalling':46} {'hit@1':>6} {'hit@5':>6}")
        for name in names:
            h1, h5 = score[name]
            lines.append(f"  {name:46} {100 * h1 / n:5.0f}% {100 * h5 / n:5.0f}%   ({h1} and {h5} of {n})")
        lines.append("")
        lines.append("  hit@1: the first answer is an expected note. hit@5: one of the first five is.")
        lines.append("  For '4D lead' an answer is a group: its leading note, or under an engram the notes it settles.")
        lines.append("  '4D lead' is what ask and the 4d feeder use. The looser rule is measured for comparison only.")
        for name in names:
            if misses[name] and not name.startswith("words only"):
                lines.append("")
                lines.append(f"  not in the first five, {name}:")
                lines += [f"    - {m}" for m in misses[name]]
    if len(qs) - n:
        m = len(qs) - n
        lines.append("")
        lines.append(f"  Questions the memory cannot answer ({m}). Recall always returns its nearest notes, so the test is "
                     f"whether the every-third-message feeder would stay quiet (best match under {floor:g}):")
        lines.append(f"    plain feeder quiet on {quiet['plain']} of {m}; 4D feeder quiet on {quiet['4D']} of {m}")
        for text, top, title in tops:
            lines.append(f"    - {text}   (nearest: {title}, match {top:.2f})")
    return "\n".join(lines)


# ---------------------------------------------------------------------------- the feeder
def feed(client, prompt: str, k: int = 3, floor: float = 0.0, timeout: float = 4.0, width: int = 220) -> list:
    """Lines for the every-third-message feeder: the working answers nearest to this message.

    A group is fed only when its best note is near enough in meaning (the same floor the plain
    feeder uses). An engram that settles that note is fed in its place, read alone.
    """
    gc, store, words, arm = engine(client, timeout=timeout)
    if words is None:
        return []
    events, note = fused(store, words, arm, prompt, 40)
    if note:                               # the embedder is down: let the hook fall back
        raise embed.EmbedError(note)
    notes = [x for x in enrich(gc, events)       # the vote holds none of the seeded principles,
             if x["type"] == "note" and x.get("nkind") not in plain.UNPROMPTED_SKIP]   # and none is fed unasked
    groups = resolve(gc, answers(notes), arm.qvec, k)
    lines = []
    for g in groups:
        top = g["hits"][0]
        if arm.scores.get(top.get("event_id"), 0.0) < floor:
            continue
        if g.get("engram"):
            e = g["engram"]
            lines.append(f"- [engram, settled {fmt(parse_utc(e['ts']), False)}] {e['title']}: {snip(e['text'], width * 2)} "
                         f"(the working answer; what it settles: banana engram show {e['name']})")
            continue
        x = g["lead"]
        date = fmt(x["hs"], False) if x["kind"] in ("stated", "inferred") and x["hs"] else "date unknown"
        line = f"- [{date}] {x['title']}: {snip(x['text'], width)}"
        rest = [m for m in g["members"] if m["eid"] != x["eid"]]
        if rest:
            line += f" (with it: {', '.join(snip(m['title'], 30) for m in rest[:3])})"
        lines.append(line)
    return lines
