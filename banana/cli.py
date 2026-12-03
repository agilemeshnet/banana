"""The banana command.

  banana init [FOLDER] [--empty]           set up a folder, starting from the Foundation; --empty: from nothing
  banana remember "text" --when WHEN       write a note (WHEN: now, 2026-03-01, 2026-03, unknown)
  banana supersede ID "text" --when WHEN   replace a note with a corrected one; the old one is kept
  banana recall "question" [--history]     read notes back by meaning
  banana seed [NAME]                       plant a seed's notes (foundation; init does this); adds nothing twice
  banana wake                              the grounding printed at the start of a session
  banana 4d ask "question"                 4D recall: grouped by meaning, dated, the settled answer first
  banana 4d back "question"                the working answer, then back through what came before it
  banana 4d slice WINDOW                   what happened then (today, "3 Dec", "Nov 2026", 2026-11-20)
  banana 4d eval QUESTIONS.jsonl           measure plain recall against 4D recall
  banana engram compose | show | list      the working answer at the apex of a discussion
  banana vista status | mint | assign      blobs of notes that sit together on the meaning map
  banana landmark add | list | check | link    the register of dated events
  banana times                             how the notes are dated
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

INIT_TEXT = """Set up a folder for the assistant: its rule file (CLAUDE.md), the Claude Code settings that
connect the hooks, three skills, and its identity in the graph.

Every Banana starts from the Foundation: a short set of principles, kept as dated notes, and a
"How you think" section in CLAUDE.md. The assistant may outgrow any of them by superseding it,
and the history stays. Nothing of yours is in it. To start with nothing: banana init FOLDER --empty

Running init again adds nothing twice."""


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
    if r.get("scrubbed"):
        n = r["scrubbed"]
        print(f"note: {n} thing{'s' if n != 1 else ''} shaped like a password or key {'were' if n != 1 else 'was'} "
              "cut out of this note before it was saved.")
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
    if r.get("scrubbed"):
        n = r["scrubbed"]
        print(f"note: {n} thing{'s' if n != 1 else ''} shaped like a password or key {'were' if n != 1 else 'was'} "
              "cut out of this note before it was saved.")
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


def cmd_4d(a) -> int:
    from . import recall4d
    fn = {"ask": recall4d.cmd_ask, "back": recall4d.cmd_back, "slice": recall4d.cmd_slice,
          "eval": recall4d.cmd_eval}.get(a.action)
    if not fn:
        print('Say which: banana 4d ask "question" | back "question" | slice WINDOW | eval QUESTIONS.jsonl')
        return 1
    with _client() as c:
        print(fn(c, a))
    return 0


def cmd_engram(a) -> int:
    from . import engram
    with _client() as c:
        if a.action == "compose":
            text = sys.stdin.read() if a.text == "-" else a.text
            print(engram.compose(c, a.name, a.title, text, a.settled, note_refs=a.note, topics=a.topic,
                                 turn_ids=a.turn, by=a.by, dry_run=a.dry_run))
        elif a.action == "show":
            print(engram.show(c, a.name))
        else:
            print(engram.list_text(c))
    return 0


def cmd_vista(a) -> int:
    from . import vista
    with _client() as c:
        if a.action == "mint":
            ok, text = vista.mint(c, dry_run=a.dry_run)
            print(text)
            return 0 if ok else 1
        print(vista.assign(c) if a.action == "assign" else vista.status(c))
    return 0


def cmd_landmark(a) -> int:
    from . import times
    with _client() as c:
        if a.action == "add":
            print(times.add(c, a.name, a.date, a.alias))
            print(times.link(c))
        elif a.action == "check":
            print(times.check_text(c))
        elif a.action == "link":
            print(times.link(c))
        else:
            print(times.list_text(c))
    return 0


def cmd_times(a) -> int:
    from . import times
    with _client() as c:
        print(times.stats_text(c, show=a.show))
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
    from . import seed
    # Every Banana starts from a seed, the Foundation unless --seed names another; --empty starts
    # with none. Both checks below stop init before anything is written.
    if a.empty and a.seed:
        raise seed.SeedError("Choose one: --empty starts the memory with nothing, --seed NAME starts it "
                             "from that seed. Nothing was written.")
    seed_name = None if a.empty else (a.seed or seed.DEFAULT)
    if seed_name:
        seed.folder(seed_name)            # an unknown seed is refused here
    with _client() as c:
        return setup.init(c, a.folder, name=a.name, user=a.user, purpose=a.purpose, force=a.force,
                          seed_name=seed_name)


def cmd_seed(a) -> int:
    from . import seed
    if not a.name:
        print(seed.list_text())
        return 0
    seed.folder(a.name)
    with _client() as c:
        print(seed.plant_text(c, a.name))
    return 0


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

    p = sub.add_parser("4d", help="4D recall: ask, back, slice, eval")
    p.set_defaults(fn=cmd_4d, action=None)
    sub4 = p.add_subparsers(dest="action")
    q = sub4.add_parser("ask", help="recall, grouped and dated, the settled answer first")
    q.add_argument("question")
    q.add_argument("--when", help="only what happened in this window, e.g. yesterday, '3 Dec', 'Nov 2026'")
    q.add_argument("--text", action="store_true", help="print each answer in full")
    q.add_argument("--discussion", action="store_true", help="print the notes behind each answer")
    q = sub4.add_parser("back", help="the working answer, then back through what came before it")
    q.add_argument("question")
    q = sub4.add_parser("slice", help="what happened in a window of time")
    q.add_argument("window")
    q = sub4.add_parser("eval", help="measure plain recall against 4D recall")
    q.add_argument("questions", nargs="?", help="a JSONL file of questions with expected note titles")
    for q in sub4.choices.values():
        q.add_argument("--layer", action="append", help="notes, engram, diary, conversation, or a kind of note")
        q.add_argument("--limit", type=int, default=6)
        q.add_argument("--unknown", action="store_true", help="include notes with no date of their own")

    p = sub.add_parser("engram", help="compose or read the working answer of a discussion")
    p.set_defaults(fn=cmd_engram, action="list")
    sube = p.add_subparsers(dest="action")
    q = sube.add_parser("compose", help="compose an engram over the notes it settles")
    q.add_argument("--name", required=True, help="a short handle; composing the same name again makes the next version")
    q.add_argument("--title", required=True)
    q.add_argument("--text", required=True, help="the working answer in plain words, or - to read standard input")
    q.add_argument("--settled", required=True, help="when the discussion settled: now, 2026-03-01, '2026-03-01 16:30'")
    q.add_argument("--note", action="append", help="a note it settles: an id, or the exact title; repeat")
    q.add_argument("--topic", action="append", help="every current note about this topic; repeat")
    q.add_argument("--turn", action="append", help="the turn_id of a conversation turn it settles; repeat")
    q.add_argument("--by", help="who composed it (default: the assistant's name)")
    q.add_argument("--dry-run", action="store_true")
    q = sube.add_parser("show", help="one chain, newest first, with what each version settles")
    q.add_argument("name")
    sube.add_parser("list", help="the working answers")

    p = sub.add_parser("vista", help="blobs of notes on the meaning map")
    p.set_defaults(fn=cmd_vista, action="status", dry_run=False)
    subv = p.add_subparsers(dest="action")
    subv.add_parser("status", help="is there a lattice")
    q = subv.add_parser("mint", help="mint a new lattice (refused under about 50 notes)")
    q.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    subv.add_parser("assign", help="place notes written since the mint")

    p = sub.add_parser("landmark", help="the register of dated events")
    p.set_defaults(fn=cmd_landmark, action="list")
    subl = p.add_subparsers(dest="action")
    q = subl.add_parser("add", help="add a dated event")
    q.add_argument("name")
    q.add_argument("date", help="the day it happened, e.g. 2026-03-10")
    q.add_argument("--alias", action="append", help="a phrase only this event uses; repeat (default: the name)")
    subl.add_parser("list", help="the register")
    subl.add_parser("check", help="test the register against the notes")
    subl.add_parser("link", help="link notes to the landmarks they name")

    p = sub.add_parser("times", help="how the notes are dated")
    p.add_argument("--show", help="one note's two times, by id")
    p.set_defaults(fn=cmd_times)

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

    p = sub.add_parser("init", help="set up a folder for the assistant, starting from the Foundation",
                       description=INIT_TEXT, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", nargs="?", default=".")
    p.add_argument("--name", help="the assistant's name (default: Banana)")
    p.add_argument("--user", help="who it works with")
    p.add_argument("--purpose", help="what it is for")
    p.add_argument("--force", action="store_true", help="replace an existing CLAUDE.md, settings.json and skills")
    p.add_argument("--empty", action="store_true", help="start with nothing: no Foundation notes and no "
                                                        "'How you think' section in CLAUDE.md. Not with --seed")
    p.add_argument("--seed", metavar="NAME", help="the seed to start from: its notes, and its section in "
                                                  "CLAUDE.md (default: foundation)")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("seed", help="write a seed's notes into the memory (banana init plants the Foundation already)")
    p.add_argument("name", nargs="?", help="the seed (foundation); leave off to list the seeds")
    p.set_defaults(fn=cmd_seed)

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
    friendly = ("GateError", "NoteError", "EmbedError", "EngramError", "TimeError", "VistaError", "Recall4DError", "SeedError")
    try:
        # a group typed without its second word falls back to its read-only default
        a.action = getattr(a, "action", None) or {"engram": "list", "vista": "status", "landmark": "list"}.get(a.cmd)
        return a.fn(a)
    except Exception as e:
        if type(e).__name__ not in friendly and not isinstance(e, ConnectionError):
            raise
        print(str(e), file=sys.stderr)
        return 1
