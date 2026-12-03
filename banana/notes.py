"""The note writer: remember and supersede.

A note is one :Passage node, born in the graph (origin 'graph'). It is never edited and never
deleted. A correction is a new note with a SUPERSEDES link pointing from the new note to the old
one; the old note stays and is marked superseded.

Every note carries two times:
  when it happened   ts (as stated), happened_start and happened_end (the range that covers it)
  when it was written   written_at (the database clock) and written_by (local wall-clock text)
The writer refuses a note with no stated time: say when it happened, or say 'unknown'.

Graph shape:
  (:Passage {id, agent, origin:'graph', kind, title, text, ts, ts_source, ts_precision, ts_detail,
             written_at, written_by, happened_start, happened_end, happened_kind, happened_basis,
             refers_to, source_file, ordinal, version, status, text_sha1, embedding, ...})
  (Passage)-[:ABOUT]->(:Topic {name, scope})
  (new Passage)-[:SUPERSEDES]->(old Passage)
"""
import datetime as dt
import hashlib
import re

from . import config, embed, scrub

KINDS = ["fact", "decision", "preference", "correction", "identity", "event", "summary", "idea",
         "foundation"]      # foundation: a principle from the Foundation, which banana init plants (seed.py)
PRECISIONS = ["second", "minute", "day", "month", "year", "unknown"]
TIME_VERSION = 1


class NoteError(ValueError):
    pass


def sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "note"


def parse_when(when: str, precision=None):
    """A stated time -> (naive local datetime or None, precision).

    Accepts: now, today, yesterday, unknown, 2026, 2026-03, 2026-03-01, 2026-03-01 09:30,
    2026-03-01T09:30:15.
    """
    w = (when or "").strip().lower()
    if not w:
        raise NoteError("Say when it happened: --when now, a date such as 2026-03-01, or unknown.")
    now = config.now().replace(tzinfo=None, microsecond=0)
    if w == "unknown":
        return None, "unknown"
    if w == "now":
        d, p = now, "minute"
    elif w == "today":
        d, p = now.replace(hour=0, minute=0, second=0), "day"
    elif w == "yesterday":
        d, p = (now - dt.timedelta(days=1)).replace(hour=0, minute=0, second=0), "day"
    elif re.fullmatch(r"\d{4}", w):
        d, p = dt.datetime(int(w), 1, 1), "year"
    elif re.fullmatch(r"\d{4}-\d{2}", w):
        d, p = dt.datetime(int(w[:4]), int(w[5:7]), 1), "month"
    else:
        try:
            d = dt.datetime.fromisoformat(w.replace(" ", "t").upper().replace("Z", ""))
        except ValueError:
            raise NoteError(f"Could not read the time '{when}'. Use now, 2026-03-01, "
                            "2026-03-01 09:30, 2026-03, 2026 or unknown.")
        d = d.replace(tzinfo=None)
        p = "day" if len(w) <= 10 else ("second" if len(w) > 16 else "minute")
    if precision:
        if precision not in PRECISIONS:
            raise NoteError(f"precision must be one of: {', '.join(PRECISIONS)}")
        p = precision
    return (None if p == "unknown" else d), p


def end_of(d: dt.datetime, prec: str) -> dt.datetime:
    if prec == "year":
        return d.replace(year=d.year + 1, month=1, day=1, hour=0, minute=0, second=0)
    if prec == "month":
        return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1, hour=0, minute=0, second=0)
    if prec == "day":
        return d + dt.timedelta(days=1)
    if prec == "second":
        return d + dt.timedelta(seconds=1)
    return d + dt.timedelta(minutes=1)


def iso(d):
    return d.isoformat(timespec="seconds") if d else None


def two_times(when: str, precision=None) -> dict:
    """The time fields for a note written now about something that happened at 'when'."""
    stated, prec = parse_when(when, precision)
    written = config.now().replace(tzinfo=None, microsecond=0)
    hs = he = refers = None
    if stated is None:
        kind, basis = "unknown", "only the record time: not after it"
    else:
        kind, basis = "stated", "stated when the note was written"
        hs, he = stated, end_of(stated, prec)
        if hs > written:              # a date after the writing is a plan, not a happening
            refers, hs, he = stated, None, None
            kind, basis = "unknown", "names a later date (a plan or a deadline); not after the record time"
    if he is None or he > written:
        he = written                  # nothing happened later than its own writing
    return {
        "ts": iso(stated) or iso(written),
        "ts_source": "stated" if stated else "written",
        "ts_precision": prec,
        "ts_detail": f"--when {when}",
        "written_by": iso(written),
        "happened_start": iso(hs),
        "happened_end": iso(he),
        "happened_kind": kind,
        "happened_basis": basis,
        "refers_to": iso(refers),
        "time_version": TIME_VERSION,
    }


def default_title(text: str) -> str:
    first = " ".join(text.strip().split())
    words = first.split(" ")
    title = " ".join(words[:10])
    return (title[:77] + "...") if len(title) > 80 or len(words) > 10 else title


def build(text: str, when: str, title=None, kind="fact", precision=None, source_file=None,
          version=1) -> dict:
    text = (text or "").strip()
    if not text:
        raise NoteError("A note needs some text.")
    if kind not in KINDS:
        raise NoteError(f"kind must be one of: {', '.join(KINDS)}")
    # Anything shaped like a password or a key is cut out before the note is written, the same
    # scrubber as the conversation record. The note keeps a count, so the cut is never silent.
    text, cut = scrub.scrub(text)
    title = (title or default_title(text)).strip()
    title, cut_title = scrub.scrub(title)
    cut += cut_title
    props = two_times(when, precision)
    tsha = sha1(text)
    stamp = props["written_by"].replace("-", "").replace(":", "")
    nid = f"note:{stamp}:{tsha[:12]}"
    nbytes = len(text.encode("utf-8"))
    props.update(
        text=text, title=title, heading=title, kind=kind, note_type=kind, origin="graph",
        source_file=source_file or f"note/{slug(title)}-{tsha[:8]}", source_anchor="", ordinal=0,
        version=version, bytes=nbytes, approx_tokens=round(nbytes / 4), text_sha1=tsha,
        content_sha=tsha, exact=True)
    if cut:
        props["scrubbed"] = cut
    return {"id": nid, "props": props, "scrubbed": cut}


def with_embedding(note: dict) -> bool:
    """Add the embedding to a built note. False if the embedder is down (the note is still written)."""
    try:
        v = embed.embed([embed.doc_text(note["props"]["title"], note["props"]["text"])],
                        embed.DOC_PREFIX)[0]
    except embed.EmbedError:
        return False
    note["props"].update(embedding=v, embedding_model=config.get("BANANA_EMBED_MODEL"),
                         embedding_version=embed.EMBED_VERSION)
    return True


Q_CREATE = """
MERGE (p:Passage {id: $id})
ON CREATE SET p += $props, p.status = 'current', p.agent = $agent, p.written_at = datetime(),
              p.embedded_at = CASE WHEN $props.embedding IS NULL THEN null ELSE datetime() END
RETURN p.id AS id, p.version AS version
"""

Q_TOPICS = """
MATCH (p:Passage {id: $id})
UNWIND $topics AS name
MERGE (t:Topic {name: name, scope: $scope})
ON CREATE SET t.agent = $agent, t.written_at = datetime(), t.kind = 'term', t.origin = 'graph'
MERGE (p)-[:ABOUT]->(t)
RETURN count(t) AS n
"""

Q_FIND = """
MATCH (p:Passage) WHERE p.id = $id OR p.id STARTS WITH $id OR p.id ENDS WITH $id
OPTIONAL MATCH (p)-[:ABOUT]->(t:Topic)
RETURN p.id AS id, p.status AS status, p.title AS title, p.kind AS kind, p.text AS text,
       p.source_file AS source_file, coalesce(p.version, 1) AS version, collect(t.name) AS topics
LIMIT 5
"""

Q_NEWER = """
MATCH (n:Passage)-[:SUPERSEDES*1..50]->(:Passage {id: $id}) WHERE n.status = 'current'
RETURN n.id AS id LIMIT 1
"""

Q_SUPERSEDE = """
MATCH (o:Passage {id: $old}) WHERE o.status = 'current'
MERGE (n:Passage {id: $id})
ON CREATE SET n += $props, n.status = 'current', n.agent = $agent, n.written_at = datetime(),
              n.embedded_at = CASE WHEN $props.embedding IS NULL THEN null ELSE datetime() END
MERGE (n)-[s:SUPERSEDES]->(o)
ON CREATE SET s.agent = $agent, s.at = datetime(), s.reason = $reason
SET o.status = 'superseded', o.superseded_at = datetime()
RETURN n.id AS id, n.version AS version
"""


def clean_topics(topics):
    out = []
    for t in topics or []:
        for part in str(t).split(","):
            part = part.strip()
            if part and part not in out:
                out.append(part)
    return out


def remember(client, text, when, title=None, kind="fact", precision=None, topics=None,
             source_file=None, writer=None) -> dict:
    """Write one note. writer is the label of who wrote it (default: the assistant, config.AGENT);
    a seed passes its own name, so a seeded note can always be told from a learned one."""
    note = build(text, when, title=title, kind=kind, precision=precision, source_file=source_file)
    embedded = with_embedding(note)
    client.run(Q_CREATE, {"id": note["id"], "props": note["props"], "agent": writer or config.AGENT})
    topics = clean_topics(topics)
    if topics:
        client.run(Q_TOPICS, {"id": note["id"], "topics": topics, "scope": config.SCOPE,
                              "agent": config.AGENT})
    link_landmarks(client, note["id"])
    return {"id": note["id"], "title": note["props"]["title"], "version": 1, "embedded": embedded,
            "topics": topics, "ts": note["props"]["ts"], "precision": note["props"]["ts_precision"],
            "scrubbed": note["scrubbed"]}


def link_landmarks(client, note_id: str) -> None:
    """Link a fresh note to the landmarks it names. Never in the way of the note itself."""
    try:
        from . import times
        times.link_note(client, note_id)
    except Exception:
        pass


def find(client, note_id: str) -> dict:
    rows = client.run(Q_FIND, {"id": note_id}, read_only=True)
    exact = [r for r in rows if r["id"] == note_id]
    rows = exact or rows
    if not rows:
        raise NoteError(f"No note with the id '{note_id}'.")
    if len(rows) > 1:
        raise NoteError(f"'{note_id}' matches more than one note: " + ", ".join(r["id"] for r in rows))
    return rows[0]


def supersede(client, old_id, text, when, title=None, kind=None, precision=None, topics=None,
              reason="") -> dict:
    old = find(client, old_id)
    if old["status"] != "current":
        newer = client.run(Q_NEWER, {"id": old["id"]}, read_only=True)
        hint = f" The current version is {newer[0]['id']}." if newer else ""
        raise NoteError(f"{old['id']} has already been superseded.{hint}")
    note = build(text, when, title=title or old["title"], kind=kind or old["kind"] or "fact",
                 precision=precision, source_file=old["source_file"], version=old["version"] + 1)
    if note["id"] == old["id"]:
        raise NoteError("The new text is the same as the old text.")
    embedded = with_embedding(note)
    rows = client.run(Q_SUPERSEDE, {"old": old["id"], "id": note["id"], "props": note["props"],
                                    "agent": config.AGENT, "reason": reason or "superseded"})
    if not rows:
        raise NoteError(f"{old['id']} was superseded by someone else a moment ago.")
    topics = clean_topics(topics) or old["topics"]
    if topics:
        client.run(Q_TOPICS, {"id": note["id"], "topics": topics, "scope": config.SCOPE,
                              "agent": config.AGENT})
    link_landmarks(client, note["id"])
    return {"id": note["id"], "old": old["id"], "title": note["props"]["title"],
            "version": note["props"]["version"], "embedded": embedded, "topics": topics,
            "ts": note["props"]["ts"], "precision": note["props"]["ts_precision"],
            "scrubbed": note["scrubbed"]}
