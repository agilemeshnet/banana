"""Two times and landmarks.

Every note carries two times, set by the note writer when it is written (notes.py):
  when it was written   written_by: the note existed by then
  when it happened      happened_start .. happened_end, never after written_by, with
                        happened_kind  'stated'    said when the note was written
                                       'inferred'  worked out from a landmark the note names
                                       'unknown'   only the record time is known: not after it
                        happened_basis what the time rests on, in words
                        refers_to      a later date the note names (a plan or a deadline)

Landmarks are the register of dated events: (:Landmark {name, date, aliases}). Each has phrases
that only that event uses. A note that names a landmark happened no earlier than it, so a
landmark gives a note with no date of its own an earliest date, labelled 'inferred'. Each
mention is linked: (Passage)-[:NAMES_LANDMARK]->(Landmark). A phrase found in a note written
before its landmark's date is not unique to that event: 'check' reports it and it is not linked.

Times are labels. They filter time slices and stamp answers with an age; they never move a note
on the meaning map. A note's text is never changed here: only its links and, for a note with no
date of its own, its inferred earliest date.

  banana landmark add "Moved house" 2026-03-10 --alias "the move"
  banana landmark list
  banana landmark check        test the register against the notes (read only)
  banana landmark link         link the notes to the landmarks they name
  banana times [--show ID]     how the notes are dated (read only)
"""
import datetime as dt
import re
import statistics

from . import config

TIME_VERSION = 2

Q_READ = """
MATCH (p:Passage)
WHERE p.status = 'current' AND coalesce(p.kind, '') <> 'frontmatter'
RETURN p.id AS id, coalesce(p.title, '') AS title, coalesce(p.text, '') AS text,
       p.happened_start AS hs, p.happened_end AS he, coalesce(p.happened_kind, 'unknown') AS kind,
       coalesce(p.happened_basis, '') AS basis, p.written_by AS wb, p.refers_to AS refers
ORDER BY p.written_by, p.id
"""

Q_LANDMARKS = """
MATCH (l:Landmark {scope: $scope})
OPTIONAL MATCH (p:Passage {status: 'current'})-[:NAMES_LANDMARK]->(l)
RETURN l.name AS name, l.date AS date, coalesce(l.aliases, []) AS aliases, count(p) AS named
ORDER BY l.date, l.name
"""

Q_ADD = """
MERGE (l:Landmark {name: $name, scope: $scope})
ON CREATE SET l.date = $date, l.aliases = $aliases, l.agent = $agent, l.written_at = datetime(),
              l.fresh = true
ON MATCH SET l.fresh = false,
             l.aliases = l.aliases + [a IN $aliases WHERE NOT a IN l.aliases]
RETURN l.date AS date, l.aliases AS aliases, l.fresh AS fresh
"""

Q_NAMES = """
UNWIND $rows AS r
MATCH (p:Passage {id: r.id})
MATCH (l:Landmark {name: r.name, scope: $scope})
MERGE (p)-[:NAMES_LANDMARK]->(l)
"""

Q_INFERRED = """
UNWIND $rows AS r
MATCH (p:Passage {id: r.id})
SET p.happened_start = r.hs, p.happened_kind = 'inferred', p.happened_basis = r.basis,
    p.time_version = $version
"""


class TimeError(ValueError):
    pass


def parse(s):
    """Naive local wall-clock ISO text, as notes store it -> datetime."""
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", ""))
    except ValueError:
        return None


def iso(d):
    return d.isoformat(timespec="seconds") if d else None


def day(d) -> str:
    return f"{d.day} {d:%b %Y}"


def alias_re(alias: str):
    """A landmark phrase as a whole word or words, case ignored."""
    pre = r"(?<![\w-])" if re.match(r"\w", alias[0]) else ""
    post = r"(?![\w])" if re.match(r"\w", alias[-1]) else ""
    return re.compile(pre + re.escape(alias) + post, re.IGNORECASE)


def landmarks(client) -> list:
    return client.run(Q_LANDMARKS, {"scope": config.SCOPE}, read_only=True)


def add(client, name: str, date: str, aliases=None) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise TimeError("A landmark needs a name.")
    try:
        d = dt.date.fromisoformat((date or "").strip())
    except ValueError:
        raise TimeError(f"Could not read the date '{date}'. Use the form 2026-03-10.")
    if d > config.now().date():
        raise TimeError("A landmark is something that has happened; that date is still ahead.")
    aliases = [a for a in dict.fromkeys(" ".join(str(a).split()) for a in (aliases or [])) if a] or [name]
    row = client.run(Q_ADD, {"name": name, "scope": config.SCOPE, "date": d.isoformat(),
                             "aliases": aliases, "agent": config.AGENT})[0]
    if row["fresh"]:
        return f"landmark added: {name}, {day(d)}; phrases: {', '.join(row['aliases'])}"
    note = "" if row["date"] == d.isoformat() else f" Its date stays {row['date']}: a landmark's date is never rewritten."
    return f"landmark already in the register: {name}; phrases now: {', '.join(row['aliases'])}.{note}"


def classify(rows: list, marks: list):
    """What the landmarks say about each note. Returns (notes by id, conflicts)."""
    rx = {m["name"]: [alias_re(a) for a in (m["aliases"] or [m["name"]])] for m in marks}
    out, conflicts = {}, []
    for r in rows:
        x = dict(r, hs=parse(r["hs"]), he=parse(r["he"]), wb=parse(r["wb"]), refers=parse(r["refers"]),
                 landmarks=[], changed=False)
        out[x["id"]] = x
        body = x["title"] + "\n" + x["text"]
        ok = []
        for m in marks:
            if not any(p.search(body) for p in rx[m["name"]]):
                continue
            d = parse(m["date"])
            if d is None:
                continue
            if x["wb"] and d.date() > x["wb"].date():
                conflicts.append((m["name"], x))          # the phrase was written before its landmark
            else:
                ok.append((m["name"], d))
        x["landmarks"] = [n for n, _ in ok]
        if not ok or x["kind"] == "stated":               # a stated time is never moved
            continue
        n, d = max(ok, key=lambda h: h[1])
        if (x["hs"] is None or d > x["hs"]) and (x["he"] is None or d < x["he"]):
            was_open = x["hs"] is None
            x["hs"], x["kind"], x["changed"] = d, "inferred", True
            mark = f"names a landmark: {n} ({day(d)})"
            x["basis"] = mark if was_open else f"{x['basis']}; {mark}"
    return out, conflicts


def read(client):
    rows = client.run(Q_READ, read_only=True)
    marks = landmarks(client)
    out, conflicts = classify(rows, marks)
    return rows, marks, out, conflicts


def link(client) -> str:
    """Link every current note to the landmarks it names, and write the inferred earliest dates."""
    rows, marks, out, conflicts = read(client)
    if not marks:
        return "The landmark register is empty. Add one with: banana landmark add NAME DATE"
    links = [{"id": x["id"], "name": n} for x in out.values() for n in x["landmarks"]]
    for i in range(0, len(links), 500):
        client.run(Q_NAMES, {"rows": links[i:i + 500], "scope": config.SCOPE})
    inferred = [{"id": x["id"], "hs": iso(x["hs"]), "basis": x["basis"]} for x in out.values() if x["changed"]]
    for i in range(0, len(inferred), 500):
        client.run(Q_INFERRED, {"rows": inferred[i:i + 500], "version": TIME_VERSION})
    named = sum(1 for x in out.values() if x["landmarks"])
    tail = f"; {len(conflicts)} mention(s) left unlinked (see: banana landmark check)" if conflicts else ""
    return (f"linked: {named} of {len(rows)} notes name a landmark ({len(links)} links); "
            f"{len(inferred)} gained an inferred earliest date{tail}")


def link_note(client, note_id: str) -> int:
    """Link one freshly written note to the landmarks it names. Returns how many."""
    marks = landmarks(client)
    if not marks:
        return 0
    rows = [r for r in client.run(Q_READ, read_only=True) if r["id"] == note_id]
    out, _ = classify(rows, marks)
    x = out.get(note_id)
    if not x or not x["landmarks"]:
        return 0
    client.run(Q_NAMES, {"rows": [{"id": note_id, "name": n} for n in x["landmarks"]], "scope": config.SCOPE})
    if x["changed"]:
        client.run(Q_INFERRED, {"rows": [{"id": note_id, "hs": iso(x["hs"]), "basis": x["basis"]}],
                                "version": TIME_VERSION})
    return len(x["landmarks"])


def list_text(client) -> str:
    marks = landmarks(client)
    if not marks:
        return ("The landmark register is empty: no dated events yet.\n"
                "Add one with: banana landmark add \"Moved house\" 2026-03-10 --alias \"the move\"")
    lines = ["The register of dated events:", ""]
    for m in marks:
        d = parse(m["date"])
        lines.append(f"  {day(d) if d else m['date']:12} {m['name']:36} named in {m['named']} "
                     f"note{'' if m['named'] == 1 else 's'}   phrases: {', '.join(m['aliases'])}")
    return "\n".join(lines)


def check_text(client) -> str:
    rows, marks, out, conflicts = read(client)
    if not marks:
        return "The landmark register is empty: nothing to check."
    if not rows:
        return f"{len(marks)} landmark(s) in the register, and no notes yet to test them against."
    lines = ["Landmark check. A hard conflict means the phrase was written before its landmark's date,",
             "so the phrase is not unique to that event and the mention is not linked.", ""]
    for m in marks:
        d = parse(m["date"])
        hits = [x for x in out.values() if m["name"] in x["landmarks"]]
        hard = [x for n, x in conflicts if n == m["name"]]
        soft = [x for x in hits if x["kind"] == "stated" and x["hs"] and d and x["hs"] < d - dt.timedelta(days=1)]
        flag = "  <-- phrase not unique" if hard else ("  (look: stated earlier than the landmark)" if soft else "")
        lines.append(f"  {m['date']} {m['name']:34} named {len(hits):4}  hard {len(hard):3}  "
                     f"stated-earlier {len(soft):3}{flag}")
        for x in (hard + soft)[:3]:
            lines.append(f"      {x['title'][:50]}, written by {iso(x['wb'])}, {x['kind']} {iso(x['hs'])}  id {x['id']}")
    return "\n".join(lines)


def width_days(x):
    if x["hs"] is None or x["he"] is None:
        return None
    return (x["he"] - x["hs"]).total_seconds() / 86400


def stats_text(client, show=None) -> str:
    rows, marks, out, _ = read(client)
    if not rows:
        return "No notes yet, so there are no times to report."
    if show:
        picked = [x for x in out.values() if x["id"] == show or x["id"].endswith(show) or x["id"].startswith(show)]
        if not picked:
            return f"No current note with the id '{show}'."
        lines = []
        for x in picked:
            extra = f"  [names a later date: {iso(x['refers'])}]" if x["refers"] else ""
            lines.append(f"{x['title']}  id {x['id']}\n  happened  {iso(x['hs']) or '?'} .. {iso(x['he']) or '?'}  "
                         f"({x['kind']}: {x['basis']}){extra}\n  written by {iso(x['wb'])}"
                         + (f"\n  names: {', '.join(x['landmarks'])}" if x["landmarks"] else ""))
        return "\n".join(lines)
    n = len(out)

    def share(k):
        return 100 * sum(1 for x in out.values() if x["kind"] == k) / n

    lines = [f"When the {n} current notes happened: stated {share('stated'):.1f}%, "
             f"inferred {share('inferred'):.1f}%, unknown {share('unknown'):.1f}%",
             f"  name a later date (a plan or a deadline): {100 * sum(1 for x in out.values() if x['refers']) / n:.1f}%",
             f"  name a landmark: {100 * sum(1 for x in out.values() if x['landmarks']) / n:.1f}% "
             f"({len(marks)} landmark{'' if len(marks) == 1 else 's'} in the register)"]
    for k in ("stated", "inferred"):
        ws = [w for w in (width_days(x) for x in out.values() if x["kind"] == k) if w is not None]
        if ws:
            lines.append(f"  {k} range, median width: {statistics.median(ws):.2f} days")
    return "\n".join(lines)
