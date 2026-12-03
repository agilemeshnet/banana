"""Seeds: an inheritance of notes. Every Banana starts from one, the foundation seed (DEFAULT):
"banana init" plants it, unless it is told --empty or --seed names another.

  banana seed                 list the seeds in this repo
  banana seed foundation      write the foundation seed into the memory by hand

A seed is a folder under templates/seeds/NAME with:
  notes.jsonl        one JSON object per line: {"key", "title", "text", "when", "precision", "kind", "topic"}
  how-you-think.md   (optional) a section that "banana init" adds to the user's rules

Seeded notes go through the ordinary note writer (notes.remember), so they pass the append-only
gate and carry both times: "when" is when the idea was written down by its author, and the
writing time is the moment of seeding. Three things mark a seeded note:
  writer       the agent label is "seed:NAME", not the assistant's own
  chain        source_file is "seed/NAME/KEY", and a correction keeps the chain
  kind         whatever the seed says (the foundation seed uses "foundation")

Seeding twice adds nothing: a note is skipped when its chain is already in the memory, whether
the seeded version is still current or the assistant has since superseded it. So a seed is a
starting point. The assistant may outgrow any seeded note with "banana supersede", the old
version stays as history, and running the seed again never puts the old words back on top.
"""
import json
import re

from . import config, notes

SEEDS = config.REPO / "templates" / "seeds"
SECTION = "how-you-think.md"
DEFAULT = "foundation"          # the seed banana init plants unless told --empty

Q_CHAIN = "MATCH (p:Passage {source_file: $f}) RETURN count(p) AS n"


class SeedError(ValueError):
    pass


def names() -> list:
    return sorted(d.name for d in SEEDS.glob("*") if (d / "notes.jsonl").is_file())


def folder(name: str):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name or "") or name not in names():
        have = ", ".join(names()) or "none"
        raise SeedError(f"There is no seed called '{name}'. Seeds in this repo: {have}.")
    return SEEDS / name


def writer(name: str) -> str:
    return f"seed:{name}"


def chain(name: str, key: str) -> str:
    return f"seed/{name}/{key}"


def read(name: str) -> list:
    rows, seen = [], set()
    path = folder(name) / "notes.jsonl"
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        r = json.loads(line)
        missing = [k for k in ("key", "title", "text", "when") if not str(r.get(k) or "").strip()]
        if missing or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", r["key"]) or r["key"] in seen:
            raise SeedError(f"{path.name} line {n}: needs key, title, text and when, and a key of its own.")
        seen.add(r["key"])
        rows.append(r)
    return rows


def section(name: str):
    """The rules section of a seed, or None when it has none."""
    path = folder(name) / SECTION
    return path.read_text(encoding="utf-8") if path.is_file() else None


def plant(client, name: str) -> dict:
    """Write the seed's notes that are not in the memory yet. Returns what was added and skipped."""
    added, skipped, bare = [], [], 0
    for r in read(name):
        f = chain(name, r["key"])
        if client.run(Q_CHAIN, {"f": f}, read_only=True)[0]["n"]:
            skipped.append(r["title"])
            continue
        out = notes.remember(client, r["text"], r["when"], title=r["title"], kind=r.get("kind") or "fact",
                             precision=r.get("precision"), topics=[r["topic"]] if r.get("topic") else None,
                             source_file=f, writer=writer(name))
        bare += not out["embedded"]
        added.append(out)
    return {"added": added, "skipped": skipped, "bare": bare}


def plant_text(client, name: str) -> str:
    got = plant(client, name)
    lines = [f"seed {name}: {len(got['added'])} added, {len(got['skipped'])} already there"]
    lines += [f"  added: {a['title']}  [{a['ts'][:7] if a['precision'] == 'month' else a['ts'][:10]}]  id {a['id']}"
              for a in got["added"]]
    if got["added"]:
        lines.append(f"These are notes like any other, written by '{writer(name)}'. The assistant may "
                     "supersede any of them as it learns; the old version stays as history.")
    if got["bare"]:
        lines.append(f"note: the embedder is not answering, so {got['bare']} of them cannot be found by "
                     "meaning yet. When Ollama is back, run: banana embed")
    return "\n".join(lines)


def list_text() -> str:
    have = names()
    if not have:
        return "There are no seeds in this repo."
    lines = [f"Seeds (banana init plants {DEFAULT} unless told --empty):"]
    for n in have:
        lines.append(f"  {n}: {len(read(n))} notes" + (", and a section that banana init adds to CLAUDE.md" if section(n) else ""))
    lines.append("Write one into the memory by hand with: banana seed NAME")
    return "\n".join(lines)
