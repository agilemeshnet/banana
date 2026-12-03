"""Wake: the grounding printed at the start of every session. Read only.

It tells the assistant what it could not otherwise know: today's date and time, its own name,
who it works with, the working answers it has settled (the latest engrams, newest first), how
the last session ended (its summary note), and what it most recently learned. Claude Code adds
this text to the session.
"""
from . import config, recall

Q_IDENTITY = f"""
MATCH (p:Passage)
WHERE p.kind = 'identity' AND {recall.CURRENT}
RETURN {recall.FIELDS}
ORDER BY p.written_at
"""

Q_COUNTS = """
MATCH (p:Passage)
RETURN count(p) AS total, sum(CASE WHEN p.status = 'current' THEN 1 ELSE 0 END) AS current
"""

Q_FOUNDATION = f"""
MATCH (p:Passage) WHERE p.kind = 'foundation' AND {recall.CURRENT}
RETURN count(p) AS n
"""

Q_CHECKPOINT = """
MATCH (d:DiaryEntry) WHERE d.kind = 'checkpoint'
RETURN d.action AS action, d.notes AS notes, d.ts AS ts, d.session_id AS session_id
ORDER BY d.ts DESC LIMIT 1
"""


Q_ENGRAMS = """
MATCH (e:Engram {agent: $agent})
WHERE NOT EXISTS { (:Engram)-[:SUPERSEDES]->(e) }
RETURN e.name AS name, coalesce(e.title, e.name) AS title, coalesce(e.version, 1) AS v, e.ts AS ts,
       coalesce(e.motion_towards, '') AS text
ORDER BY e.ts DESC LIMIT $k
"""

Q_SUMMARY = f"""
MATCH (p:Passage)
WHERE p.kind = 'summary' AND {recall.CURRENT}
RETURN {recall.FIELDS}, toString(p.written_at) AS written_at
ORDER BY p.written_at DESC LIMIT 1
"""

Q_LAST_SESSION = """
MATCH (s:Session)-[:CONTAINS_TURN]->(t:ConversationTurn)
WHERE s.session_id <> $skip
WITH s, min(t.timestamp) AS first, max(t.timestamp) AS last, count(t) AS turns
ORDER BY last DESC LIMIT 1
RETURN s.session_id AS session_id, toString(first) AS first, toString(last) AS last, turns
"""

Q_LAST_WORDS = """
MATCH (:Session {session_id: $sid})-[:CONTAINS_TURN]->(t:ConversationTurn {role: 'user'})
RETURN t.content AS content ORDER BY t.timestamp DESC LIMIT 2
"""


def short(text: str, width: int) -> str:
    body = " ".join((text or "").split())
    return body if len(body) <= width else body[:width - 3] + "..."


def engram_lines(client, k: int = 3) -> list:
    """The working answers: the newest engram in each chain, latest settled first."""
    from . import engram
    rows = client.run(Q_ENGRAMS, {"agent": config.engram_agent(), "k": k}, read_only=True)
    if not rows:
        return []
    lines = ["\n## Working answers (the latest engrams, newest first)"]
    lines += [f"- [settled {engram.stamp(engram.local(r['ts']))}] {r['title']} ({r['name']} v{r['v']}): "
              f"{short(r['text'], 320)}" for r in rows]
    lines.append("An engram is the settled answer of a discussion. What lies under one: banana 4d back \"the question\"")
    return lines


def summary_lines(client, session_id: str = ""):
    """The latest session summary, and a plain word when a later session ended without one."""
    from . import engram
    rows = client.run(Q_SUMMARY, read_only=True)
    summary = rows[0] if rows else None
    lines = []
    if summary:
        lines.append("\n## The last session summary")
        lines.append(f"- [{recall.show_date(summary['ts'], summary['prec'])}] {summary['title']}: "
                     f"{short(summary['text'], 900)}")
    last = client.run(Q_LAST_SESSION, {"skip": session_id or ""}, read_only=True)
    if last:
        s = last[0]
        first, written = engram.local(s["first"]), engram.local(summary["written_at"]) if summary else None
        if first and (written is None or written < first):
            words = client.run(Q_LAST_WORDS, {"sid": s["session_id"]}, read_only=True)
            lines.append(f"\nThe most recent recorded session ({engram.stamp(engram.local(s['last']))}, "
                         f"{s['turns']} turns) has no summary" + (", so the one above is older." if summary else "."))
            lines += [f"- the user's last words then: {short(w['content'], 160)}" for w in reversed(words)]
    return lines, (summary["id"] if summary else None)


def date_line() -> str:
    n = config.now()
    return f"Now: {n.strftime('%A')} {n.day} {n.strftime('%B %Y, %H:%M')} ({config.tz_label()})."


def text(client, recent_n: int = 8, budget: int = 1500, session_id: str = "") -> str:
    name = config.get("BANANA_NAME") or "Banana"
    lines = [f"# {name}: waking", date_line(), f"You are {name}. Your memory is the graph on this computer."]
    counts = client.run(Q_COUNTS, read_only=True)[0]
    identity = client.run(Q_IDENTITY, read_only=True)
    if identity:
        lines.append("\n## Who you are and who you work with")
        lines += [f"- {r['title']}: {' '.join(r['text'].split())}" for r in identity]
    total = counts["total"] or 0
    if total == 0:
        lines.append("\nYour memory is empty: this is the beginning. Learn as you go, and write down "
                     "what matters with 'banana remember'.")
        return "\n".join(lines)
    shown = None
    for part in (engram_lines, lambda c: summary_lines(c, session_id)):
        try:                                  # the working answers never get in the way of waking
            got = part(client)
            if isinstance(got, tuple):
                got, shown = got
            lines += got
        except Exception:
            pass
    rows = [r for r in recall.recent(client, recent_n + len(identity) + 1, skip=recall.UNPROMPTED_SKIP)
            if r["kind"] != "identity" and r["id"] != shown][:recent_n]
    if rows:
        lines.append(f"\n## Most recent notes ({counts['current']} current, {total} in all)")
        used = recall.tok("\n".join(lines))
        for r in rows:
            body = " ".join(r["text"].split())
            if len(body) > 300:
                body = body[:297] + "..."
            line = f"- [{recall.show_date(r['ts'], r['prec'])}] {r['title']}: {body}"
            used += recall.tok(line)
            if used > budget:
                break
            lines.append(line)
    seeded = client.run(Q_FOUNDATION, read_only=True)[0]["n"]
    if seeded:
        lines.append(f"\nYou also carry {seeded} foundation note{'' if seeded == 1 else 's'}: the standpoint you "
                     "were seeded with, yours to outgrow by superseding. They are not listed here; "
                     "recall finds them when you ask why.")
    lines.append("\nFor anything else, ask your memory: banana recall \"your question\"")
    return "\n".join(lines)


def last_checkpoint(client):
    rows = client.run(Q_CHECKPOINT, read_only=True)
    return rows[0] if rows else None
