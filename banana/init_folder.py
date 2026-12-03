"""banana init: give a folder its assistant.

Copies the rule file, the Claude Code settings (hooks, permission to run banana, Claude
Code's own file memory switched off) and the skills (dream, bookend, recall) into the folder,
and writes the assistant's identity into the graph as notes. Then it plants the Foundation
(seed.DEFAULT): its notes into the graph, and its "How you think" section into the folder's
CLAUDE.md. --empty leaves both out. Nothing personal is ever written into the Banana repo itself.
"""
import json
import sys
from pathlib import Path

from . import config, notes, recall

TEMPLATES = config.REPO / "templates"

Q_IDENTITY = f"""
MATCH (p:Passage) WHERE p.kind = 'identity' AND p.title = $title AND {recall.CURRENT}
RETURN p.id AS id, p.text AS text LIMIT 1
"""

Q_SEEDED = f"""
MATCH (p:Passage) WHERE p.source_file STARTS WITH 'seed/' AND {recall.CURRENT}
RETURN count(p) AS n
"""


def fill(value, mapping: dict):
    if isinstance(value, str):
        for k, v in mapping.items():
            value = value.replace("{{" + k + "}}", v)
        return value
    if isinstance(value, list):
        return [fill(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: fill(v, mapping) for k, v in value.items()}
    return value


def shell_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def ask(question: str, default: str) -> str:
    if not sys.stdin.isatty():
        return default
    answer = input(f"{question} [{default}]: ").strip()
    return answer or default


def write_identity(client, title: str, text: str) -> str:
    rows = client.run(Q_IDENTITY, {"title": title}, read_only=True)
    if rows and " ".join(rows[0]["text"].split()) == " ".join(text.split()):
        return "unchanged"
    if rows:
        notes.supersede(client, rows[0]["id"], text, "now", reason="banana init run again")
        return "updated"
    notes.remember(client, text, "now", title=title, kind="identity", topics=["identity"])
    return "written"


def add_section(path: Path, text: str) -> str:
    """Add a seed's rules section to the end of the user's rule file, once."""
    heading = next((line.strip() for line in text.splitlines() if line.startswith("## ")), "")
    try:
        have = path.read_text(encoding="utf-8")
    except OSError:
        return "not added: there is no rule file"
    if heading and heading in have:
        return "already there"
    path.write_text(have.rstrip("\n") + "\n\n" + text.strip() + "\n", encoding="utf-8")
    return "added"


def init(client, folder: str, name=None, user=None, purpose=None, force: bool = False,
         seed_name=None) -> int:
    target = Path(folder).expanduser().resolve()
    if config.REPO == target or config.REPO in target.parents:
        print("Choose a folder outside the Banana repo: the assistant's own folder holds your settings.")
        return 1
    target.mkdir(parents=True, exist_ok=True)

    name = name or ask("What is the assistant's name?", config.get("BANANA_NAME") or "Banana")
    user = user if user is not None else ask("Who will it work with? (a first name or a few words)", "")
    purpose = purpose if purpose is not None else ask("What is it for? (a sentence)", "")

    banana_bin = str(config.REPO / "bin" / "banana")
    mapping = {"NAME": name, "BANANA": banana_bin, "BANANA_Q": shell_quote(banana_bin),
               "RUNTIME": str(config.runtime()), "RUNTIME_Q": shell_quote(str(config.runtime()))}

    # The template is kept as rules.md, not CLAUDE.md, so Claude Code does not load it as live
    # rules while someone works on Banana itself. It becomes CLAUDE.md in the user's folder.
    rules = fill((TEMPLATES / "rules.md").read_text(encoding="utf-8"), mapping)
    settings = fill(json.loads((TEMPLATES / "settings.json").read_text(encoding="utf-8")), mapping)
    files = [(target / "CLAUDE.md", rules),
             (target / ".claude" / "settings.json", json.dumps(settings, indent=2) + "\n")]
    # The skills: short routines the assistant follows when asked (/dream, /bookend, /recall).
    for skill in sorted((TEMPLATES / "skills").glob("*/SKILL.md")):
        files.append((target / ".claude" / "skills" / skill.parent.name / "SKILL.md",
                      fill(skill.read_text(encoding="utf-8"), mapping)))
    blocked = [p for p, _ in files if p.exists() and not force]
    if blocked:
        print("These files already exist and were left alone (use --force to replace them):")
        for p in blocked:
            print(f"  {p}")
    for path, text in files:
        if path in blocked:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path}")

    config.set_env_value("BANANA_NAME", name)
    print(f"identity: name {write_identity(client, 'My name', f'My name is {name}.')}")
    if user.strip():
        print(f"identity: who I work with {write_identity(client, 'Who I work with', user.strip())}")
    if purpose.strip():
        print(f"identity: what I am for {write_identity(client, 'What I am for', purpose.strip())}")
    if seed_name:
        # The Foundation unless --seed named another: the seed's section goes into the user's rule
        # file (never into a template here) and its notes go into the graph. Both are safe to repeat.
        from . import seed
        text = seed.section(seed_name)
        if text:
            print(f"seed {seed_name}: section in {target / 'CLAUDE.md'} {add_section(target / 'CLAUDE.md', fill(text, mapping))}")
        print(seed.plant_text(client, seed_name))
    else:
        # --empty: no seed. Nothing is ever deleted, so a memory that already holds seeded notes
        # (from an earlier init, or banana seed) keeps them, and init says so rather than let it pass.
        have = client.run(Q_SEEDED, read_only=True)[0]["n"]
        if have:
            print(f"no seed planted (--empty), but this memory already holds {have} seeded note"
                  f"{'' if have == 1 else 's'} from before. --empty removes nothing: Banana never deletes. "
                  "To start with nothing at all, see \"Backing up, and starting again\" in the README.")
        else:
            print("no seed planted (--empty): the memory starts with nothing but the answers above.")
    print(f"\n{name} is ready. Start it with:\n  cd {shell_quote(str(target))} && claude")
    return 0 if not blocked else 2
