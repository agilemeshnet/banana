"""Wake: the grounding printed at the start of every session. Read only.

It tells the assistant what it could not otherwise know: today's date and time, its own name,
who it works with, and what it most recently learned. Claude Code adds this text to the session.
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

Q_CHECKPOINT = """
MATCH (d:DiaryEntry) WHERE d.kind = 'checkpoint'
RETURN d.action AS action, d.notes AS notes, d.ts AS ts, d.session_id AS session_id
ORDER BY d.ts DESC LIMIT 1
"""


def date_line() -> str:
    n = config.now()
    return f"Now: {n.strftime('%A')} {n.day} {n.strftime('%B %Y, %H:%M')} ({config.tz_label()})."


def text(client, recent_n: int = 8, budget: int = 1500) -> str:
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
    rows = [r for r in recall.recent(client, recent_n + len(identity)) if r["kind"] != "identity"][:recent_n]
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
    lines.append("\nFor anything else, ask your memory: banana recall \"your question\"")
    return "\n".join(lines)


def last_checkpoint(client):
    rows = client.run(Q_CHECKPOINT, read_only=True)
    return rows[0] if rows else None
