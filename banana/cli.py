"""The banana command.

  banana init [FOLDER]                     set up a folder: rule file, hooks, identity in the graph
  banana remember "text" --when WHEN       write a note (WHEN: now, 2026-03-01, 2026-03, unknown)
  banana supersede ID "text" --when WHEN   replace a note with a corrected one; the old one is kept
  banana recall "question" [--history]     read notes back by meaning
  banana wake                              the grounding printed at the start of a session
  banana doctor                            check that every part is working
  banana db start | stop | status          the database
  banana schema                            load the indexes (safe to repeat)
  banana embed                             embed any notes written while the embedder was down
  banana cypher "MATCH ..."                a read-only query through the append-only gate
  banana say "words"                       test the voice
  banana hook NAME                         called by Claude Code, not by hand
"""
import argparse
import json
import sys

from . import __version__, config


def _client():
    from .client import GraphClient
    return GraphClient()


def cmd_remember(a) -> int:
    from . import notes
    text = sys.stdin.read() if a.text == "-" else a.text
    with _client() as c:
        r = notes.remember(c, text, a.when, title=a.title, kind=a.kind, precision=a.precision, topics=a.topic)
    print(f"remembered: {r['title']}  [{r['ts'][:16].replace('T', ' ')}, {r['precision']}]  id {r['id']}"
          + (f"  topics: {', '.join(r['topics'])}" if r["topics"] else ""))
    if not r["embedded"]:
        print("note: the embedder is not answering, so this note cannot be found by meaning yet. "
              "When Ollama is back, run: banana embed")
    return 0


def cmd_supersede(a) -> int:
    from . import notes
    text = sys.stdin.read() if a.text == "-" else a.text
    with _client() as c:
        r = notes.supersede(c, a.id, text, a.when, title=a.title, kind=a.kind, precision=a.precision,
                            topics=a.topic, reason=a.reason or "")
    print(f"superseded: {r['old']} is kept as history; version {r['version']} is now current  id {r['id']}")
    if not r["embedded"]:
        print("note: the embedder is not answering. When Ollama is back, run: banana embed")
    return 0


def cmd_recall(a) -> int:
    from . import recall
    with _client() as c:
        if a.recent is not None:
            rows = recall.recent(c, a.recent or a.k, kind=a.kind)
            out = recall.render(c, rows, "# recall: newest notes", a.history, a.budget)
        elif a.topic:
            rows = recall.by_topic(c, a.topic)
            out = recall.render(c, rows, f'# recall: topic "{a.topic}"', a.history, a.budget)
        elif a.question:
            out = recall.ask(c, a.question, k=a.k, words=a.words, with_history=a.history, budget=a.budget)
        else:
            print('Ask something: banana recall "your question"  (or --recent, or --topic NAME)')
            return 1
    print(out)
    return 0


def cmd_wake(a) -> int:
    from . import wake
    with _client() as c:
        print(wake.text(c))
    return 0


def cmd_doctor(a) -> int:
    from . import doctor
    return doctor.run()


def cmd_db(a) -> int:
    from . import db
    result = {"start": db.start, "stop": db.stop, "status": db.status}[a.action]()
    print(f"database: {result}")
    return 0 if not result.startswith(("failed", "stop failed", "not installed")) else 1


def cmd_schema(a) -> int:
    lines = (config.REPO / "schema.cypher").read_text(encoding="utf-8").splitlines()
    statements = [s.strip().rstrip(";") for s in lines if s.strip() and not s.strip().startswith("//")]
    with _client() as c:
        for s in statements:
            c.run(s)
        c.run("CALL db.awaitIndexes(120)")
    print(f"schema: {len(statements)} statements loaded")
    return 0


def cmd_embed(a) -> int:
    from . import embed
    with _client() as c:
        n = embed.fill_missing(c)
    print(f"embedded {n} note{'s' if n != 1 else ''}")
    return 0


def cmd_cypher(a) -> int:
    with _client() as c:
        rows = c.run(a.query, read_only=True)
    for r in rows:
        print(json.dumps(r, ensure_ascii=False, default=str))
    print(f"({len(rows)} row{'s' if len(rows) != 1 else ''})")
    return 0


def cmd_init(a) -> int:
    from . import init_folder as setup
    with _client() as c:
        return setup.init(c, a.folder, name=a.name, user=a.user, purpose=a.purpose, force=a.force)


def cmd_say(a) -> int:
    from . import voice
    print(voice.speak(voice.first_sentence(a.words) if a.first else a.words, wait=True))
    return 0


def cmd_hook(a) -> int:
    from . import hooks
    return hooks.run(a.name)


def parser() -> argparse.ArgumentParser:
    from . import notes
    ap = argparse.ArgumentParser(prog="banana", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"banana {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    def note_args(p):
        p.add_argument("text", help="the note, or - to read it from standard input")
        p.add_argument("--when", required=True,
                       help="when it happened: now, today, yesterday, 2026-03-01, '2026-03-01 09:30', 2026-03, 2026, unknown")
        p.add_argument("--precision", choices=notes.PRECISIONS, help="how exact --when is (worked out if left off)")
        p.add_argument("--title", help="a short title (default: the first words of the note)")
        p.add_argument("--topic", action="append", help="a topic it is about; repeat for more")

    p = sub.add_parser("remember", help="write a note")
    note_args(p)
    p.add_argument("--kind", choices=notes.KINDS, default="fact")
    p.set_defaults(fn=cmd_remember)

    p = sub.add_parser("supersede", help="replace a note with a corrected one")
    p.add_argument("id", help="the id of the note being replaced (any unique start or end of it)")
    note_args(p)
    p.add_argument("--kind", choices=notes.KINDS)
    p.add_argument("--reason", help="why it changed")
    p.set_defaults(fn=cmd_supersede)

    p = sub.add_parser("recall", help="read notes back")
    p.add_argument("question", nargs="?")
    p.add_argument("--history", action="store_true", help="also show the earlier versions each note replaced")
    p.add_argument("--words", action="store_true", help="search by words instead of meaning")
    p.add_argument("--recent", nargs="?", type=int, const=0, help="the newest notes (optionally how many)")
    p.add_argument("--topic", help="current notes about this topic")
    p.add_argument("--kind", choices=notes.KINDS, help="with --recent: only this kind")
    p.add_argument("-k", type=int, default=5, help="how many notes (default 5)")
    p.add_argument("--budget", type=int, default=1500, help="most tokens to print (0: no limit)")
    p.set_defaults(fn=cmd_recall)

    sub.add_parser("wake", help="print the start-of-session grounding").set_defaults(fn=cmd_wake)
    sub.add_parser("doctor", help="check that everything works").set_defaults(fn=cmd_doctor)
    p = sub.add_parser("db", help="start, stop or check the database")
    p.add_argument("action", choices=["start", "stop", "status"])
    p.set_defaults(fn=cmd_db)
    sub.add_parser("schema", help="load the indexes").set_defaults(fn=cmd_schema)
    sub.add_parser("embed", help="embed notes that have no embedding").set_defaults(fn=cmd_embed)
    p = sub.add_parser("cypher", help="run a read-only query through the gate")
    p.add_argument("query")
    p.set_defaults(fn=cmd_cypher)

    p = sub.add_parser("init", help="set up a folder for the assistant")
    p.add_argument("folder", nargs="?", default=".")
    p.add_argument("--name", help="the assistant's name (default: Banana)")
    p.add_argument("--user", help="who it works with")
    p.add_argument("--purpose", help="what it is for")
    p.add_argument("--force", action="store_true", help="replace an existing CLAUDE.md and settings.json")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("say", help="test the voice")
    p.add_argument("words")
    p.add_argument("--first", action="store_true", help="speak only the first sentence, as the hook does")
    p.set_defaults(fn=cmd_say)

    p = sub.add_parser("hook", help="called by Claude Code")
    from .hooks import HOOKS
    p.add_argument("name", choices=sorted(HOOKS))
    p.set_defaults(fn=cmd_hook)
    return ap


def main(argv=None) -> int:
    ap = parser()
    a = ap.parse_args(argv)
    if not getattr(a, "fn", None):
        ap.print_help()
        return 1
    from .client import GateError
    from .embed import EmbedError
    from .notes import NoteError
    try:
        return a.fn(a)
    except (GateError, NoteError, EmbedError, ConnectionError) as e:
        print(str(e), file=sys.stderr)
        return 1
