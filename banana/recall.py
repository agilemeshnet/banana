"""Plain recall: read notes back by meaning. Read only.

  banana recall "when do the tomatoes go out"     nearest current notes by meaning
  banana recall "tomatoes" --history              ... and the earlier versions each one replaced
  banana recall "bottom bracket" --words          search by words instead of meaning
  banana recall --recent 10                       the newest notes
  banana recall --topic garden                    current notes about a topic

The question is embedded and the vector index finds the nearest notes. Superseded notes are
left out unless --history asks for them. A seeded principle (kind foundation) is shown only when
it is the nearest note or close behind it (see FOUNDATION_MARGIN). If the embedder is down, recall falls back to a
search by words and says so.
"""
import re

from . import config, embed

STOP = set("a an and are as at be by for from how i in is it its me my of on or our the this to was "
           "what when where which who why with do does did can should must so we you your about".split())

FIELDS = """p.id AS id, coalesce(p.title, '') AS title, p.text AS text, p.kind AS kind,
       p.ts AS ts, p.ts_precision AS prec, p.happened_kind AS hkind, p.refers_to AS refers,
       p.written_by AS written_by, coalesce(p.version, 1) AS version"""

CURRENT = """p.status = 'current' AND NOT EXISTS { (:Passage)-[:SUPERSEDES]->(p) }
  AND coalesce(p.kind, '') <> 'frontmatter'"""

# Seeded principles (kind foundation) must never crowd what the assistant learned for itself.
# Two rules keep them in their place:
#   unasked  they are left out of what arrives by itself: the feeder, the notes fed after a
#            compaction, and the "most recent notes" of the wake text;
#   asked    in recall by meaning and in 4D ask and back, a seeded principle is shown only when
#            it is the nearest note to the question or within FOUNDATION_MARGIN of the nearest.
#            They are written in general words, so they sit fairly near to almost any question;
#            without the margin a small memory would answer "when do the tomatoes go out" with
#            one tomato note and four principles. In 4D they also take no part in the vote that
#            orders the assistant's own notes; they are admitted by this rule only afterwards,
#            behind every own note that is nearer (recall4d.admit).
# Searches that name what they want (--words, --recent, --topic, --kind, 4d slice, --layer
# foundation) show them like any other note.
UNPROMPTED_SKIP = ("foundation",)
FOUNDATION_MARGIN = 0.08      # in the index's score, where 1.0 is the same meaning and 0.5 is unrelated


def uncrowd(rows: list, score=None, kind=None) -> list:
    """Drop seeded principles that are well behind the nearest hit. Order is kept."""
    score = score or (lambda r: r.get("score") or 0.0)
    kind = kind or (lambda r: r.get("kind"))
    if not rows:
        return rows
    best = max(score(r) for r in rows)
    return [r for r in rows if kind(r) not in UNPROMPTED_SKIP or score(r) >= best - FOUNDATION_MARGIN]

Q_DENSE = f"""
CALL db.index.vector.queryNodes('passage_embedding', $pool, $v) YIELD node AS p, score
WHERE {CURRENT} AND NOT coalesce(p.kind, '') IN $skip
RETURN {FIELDS}, score
ORDER BY score DESC LIMIT $k
"""

Q_WORDS = f"""
CALL db.index.fulltext.queryNodes('passage_fulltext', $lucene, {{limit: 100}}) YIELD node AS p, score
WHERE {CURRENT}
RETURN {FIELDS}, score
ORDER BY score DESC LIMIT $k
"""

Q_RECENT = f"""
MATCH (p:Passage)
WHERE {CURRENT} AND ($kind IS NULL OR p.kind = $kind) AND NOT coalesce(p.kind, '') IN $skip
RETURN {FIELDS}, null AS score
ORDER BY p.written_at DESC LIMIT $k
"""

Q_TOPIC = f"""
MATCH (p:Passage)-[:ABOUT]->(t:Topic {{scope: $scope}})
WHERE toLower(t.name) = toLower($topic) AND {CURRENT}
RETURN DISTINCT {FIELDS}, null AS score
ORDER BY ts DESC LIMIT $k
"""

Q_HISTORY = """
MATCH (p:Passage {id: $id})-[:SUPERSEDES*1..50]->(o:Passage)
RETURN DISTINCT o.id AS id, coalesce(o.version, 1) AS version, o.text AS text, o.ts AS ts,
       o.ts_precision AS prec, o.written_by AS written_by, toString(o.superseded_at) AS replaced
ORDER BY version DESC
"""

Q_COUNT = "MATCH (p:Passage) RETURN count(p) AS n"


def tok(s: str) -> int:
    return round(len(s.encode("utf-8")) / 4)


def show_date(ts, prec) -> str:
    if not ts or prec == "unknown":
        return "date unknown"
    if prec == "year":
        return ts[:4]
    if prec == "month":
        return ts[:7]
    if prec == "day":
        return ts[:10]
    return ts[:16].replace("T", " ")


def lucene(question: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9]+", question.lower()) if w not in STOP and len(w) > 1]
    return " OR ".join(dict.fromkeys(words))


def by_meaning(client, question: str, k: int = 5, timeout: float = 60.0, skip=()) -> list:
    """skip: kinds of note to leave out. Asked recall leaves nothing out; the feeder leaves out
    UNPROMPTED_SKIP."""
    v = embed.embed([question], embed.QUERY_PREFIX, timeout=timeout)[0]
    return client.run(Q_DENSE, {"v": v, "k": k, "pool": max(20, k * 4) + (20 if skip else 0),
                                "skip": list(skip)}, read_only=True)


def by_words(client, question: str, k: int = 5) -> list:
    q = lucene(question)
    return client.run(Q_WORDS, {"lucene": q, "k": k}, read_only=True) if q else []


def recent(client, k: int = 5, kind=None, skip=()) -> list:
    return client.run(Q_RECENT, {"k": k, "kind": kind, "skip": list(skip)}, read_only=True)


def by_topic(client, topic: str, k: int = 20) -> list:
    return client.run(Q_TOPIC, {"topic": topic, "k": k, "scope": config.SCOPE}, read_only=True)


def history(client, note_id: str) -> list:
    return client.run(Q_HISTORY, {"id": note_id}, read_only=True)


def block(r: dict, olds=None) -> str:
    bits = [r["kind"] or "note"]
    if r["version"] > 1:
        bits.append(f"version {r['version']}")
    if r.get("score") is not None:
        bits.append(f"match {r['score']:.2f}")
    head = f"[{show_date(r['ts'], r['prec'])}] {r['title']}  ({', '.join(bits)})  id {r['id']}"
    lines = [head, r["text"].strip()]
    if r.get("refers"):
        lines.append(f"  (names a later date: {r['refers'][:10]})")
    for o in olds or []:
        when = (o.get("replaced") or "")[:16].replace("T", " ")
        lines.append(f"  earlier, version {o['version']} [{show_date(o['ts'], o['prec'])}]"
                     f"{', replaced ' + when + ' UTC' if when else ''}  id {o['id']}")
        lines.append("    " + " ".join(o["text"].split()))
    return "\n".join(lines)


def render(client, rows: list, header: str, with_history: bool = False, budget: int = 1500) -> str:
    if not rows:
        n = client.run(Q_COUNT, read_only=True)[0]["n"]
        tail = "The memory is empty so far." if n == 0 else "Nothing matched."
        return f"{header}\n{tail}"
    blocks = [block(r, history(client, r["id"]) if with_history else None) for r in rows]
    keep = len(blocks)
    while keep > 1 and budget > 0 and tok(header + "\n\n".join(blocks[:keep])) > budget:
        keep -= 1
    out = header + "\n" + "\n\n".join(blocks[:keep])
    if keep < len(blocks):
        out += f"\n\n({len(blocks) - keep} more left out to stay within {budget} tokens; raise --budget to see them)"
    return out


def ask(client, question: str, k: int = 5, words: bool = False, with_history: bool = False,
        budget: int = 1500) -> str:
    note = ""
    if words:
        rows, how = by_words(client, question, k), "by words"
    else:
        try:
            rows, how = uncrowd(by_meaning(client, question, k * 3 + 10))[:k], "by meaning"
        except embed.EmbedError as e:
            rows, how = by_words(client, question, k), "by words"
            note = f"\n(The embedder is not answering, so this is a search by words. {e})"
    header = f'# recall {how}: "{question}"{note}'
    return render(client, rows, header, with_history, budget)
