#!/usr/bin/env python3
"""Load a made-up corpus of notes into a throwaway memory, for the Stage 3 test.

  load_corpus.py NOTES.jsonl [--limit N]

One JSON object per line, ordered by "when":
  {"title", "text", "when", "precision", "kind", "topic", "supersedes_title" (on corrections only)}
A correction is written with supersede over the current note of that title, so the old version
is kept as history. A note whose exact text is already in the memory is skipped, so the loader
can be run again, or run first with --limit and then in full. Run it with the runtime's Python:
  BANANA_RUNTIME=/path/to/test-runtime $BANANA_RUNTIME/venv/bin/python tests/load_corpus.py tests/fixtures/notes.jsonl
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from banana import notes, recall  # noqa: E402
from banana.client import GraphClient  # noqa: E402

Q_HAVE = "MATCH (p:Passage {text_sha1: $sha}) RETURN count(p) AS n"
Q_TITLE = f"MATCH (p:Passage) WHERE p.title = $title AND {recall.CURRENT} RETURN p.id AS id"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("--limit", type=int, default=0, help="load only the first N notes")
    a = ap.parse_args()
    rows = [json.loads(line) for line in open(a.file, encoding="utf-8") if line.strip()]
    if a.limit:
        rows = rows[:a.limit]
    new = corrected = skipped = bare = 0
    with GraphClient() as c:
        for r in rows:
            text = r["text"].strip()
            if c.run(Q_HAVE, {"sha": notes.sha1(text)}, read_only=True)[0]["n"]:
                skipped += 1
                continue
            common = dict(title=r["title"], kind=r.get("kind") or "fact", precision=r.get("precision"),
                          topics=[r["topic"]] if r.get("topic") else None)
            if r.get("supersedes_title"):
                old = c.run(Q_TITLE, {"title": r["supersedes_title"]}, read_only=True)
                if len(old) != 1:
                    print(f"cannot correct '{r['supersedes_title']}': found {len(old)} current notes of that title")
                    return 1
                out = notes.supersede(c, old[0]["id"], text, r["when"], reason="corrected in the corpus", **common)
                corrected += 1
            else:
                out = notes.remember(c, text, r["when"], **common)
                new += 1
            bare += not out["embedded"]
    print(f"corpus: {len(rows)} read; {new} new notes, {corrected} corrections, {skipped} already there"
          + (f"; {bare} without an embedding (run: banana embed)" if bare else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
