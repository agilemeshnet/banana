#!/usr/bin/env python3
"""Check that docs/FOUNDATION.md still tells the truth about the repo, so it cannot quietly rot.

  check_doc.py REPO

Every file and folder it names in backticks must exist; every test step ("tests/stage1.sh,
step 7") must be a step of that test; every banana command and option must be one the command
line knows; every function must be defined in the package. Called by tests/seed.sh (step 8).
Prints "nothing missing" or one line per thing that is.
"""
import re, sys
from pathlib import Path
repo = Path(sys.argv[1])
sys.path.insert(0, str(repo))
from banana import cli
doc = (repo / "docs" / "FOUNDATION.md").read_text(encoding="utf-8")
readme = (repo / "README.md").read_text(encoding="utf-8")
flat = " ".join(doc.split())
ticks = re.findall(r"`([^`]+)`", flat)
bad = []

# files and folders
paths = sorted({t for t in ticks if re.fullmatch(r"[\w./-]+(\.(py|sh|md|cypher|jsonl|json|txt)|/)", t)})
bad += [f"missing file: {p}" for p in paths if not (repo / p).exists()]

# test steps: `tests/stage1.sh` (step 7)   `tests/stage1.sh`, step 8   `tests/seed.sh`, steps 5 and 6
steps = []
for m in re.finditer(r"`(tests/[\w.]+\.sh)`[ ,(]*steps? (\d+)(?: and (\d+))?", flat):
    steps += [(m.group(1), n) for n in m.groups()[1:] if n]
for f, n in steps:
    if not (repo / f).exists() or not re.search(rf'^echo "--- {n}\. ', (repo / f).read_text(encoding="utf-8"), re.M):
        bad.append(f"missing test step: {f} step {n}")

# commands: `banana supersede`, `banana 4d slice`, `banana recall --history`
parser = cli.parser()
subs = {}
for action in parser._subparsers._group_actions:
    subs.update(action.choices)
cmds = sorted({t for t in ticks if t.startswith("banana ") and "/" not in t})
cmds += sorted({" ".join(m.split()) for m in re.findall(r"^    bin/(banana [a-z0-9 ]+?)(?:  | ~|$)", doc, re.M)})
for c in cmds:
    words = c.split()[1:]
    if words[0] not in subs:
        bad.append(f"no such command: {c}"); continue
    inner = [a for a in subs[words[0]]._actions if getattr(a, "choices", None) and not a.option_strings]
    if len(words) > 1 and not words[1].startswith("-") and inner and isinstance(inner[0].choices, dict):
        if words[1] not in inner[0].choices:
            bad.append(f"no such command: {c}")
    for flag in [w for w in words if w.startswith("--")]:
        if flag not in subs[words[0]].format_help():
            bad.append(f"no such option: {c}")

# functions named in backticks
code = "\n".join(p.read_text(encoding="utf-8") for p in (repo / "banana").glob("*.py"))
funcs = sorted({t for t in ticks if re.fullmatch(r"[a-z]+(_[a-z]+)+", t)})
bad += [f"no such function: {f}" for f in funcs if not re.search(rf"^def {f}\(", code, re.M)]

# the numbered rules it quotes, and the README heading it points at
rules = (repo / "templates" / "rules.md").read_text(encoding="utf-8")
if not re.search(r"^2\. .*\n?.*Write the\s+resolution", rules, re.M): bad.append("rule 2 is no longer 'write the resolution'")
if not re.search(r"^3\. Never put a password", rules, re.M): bad.append("rule 3 is no longer about passwords")
if "## Backing up, and starting again" not in readme: bad.append("the README heading 'Backing up, and starting again' is gone")
if "docs/FOUNDATION.md" not in readme: bad.append("the README does not link the doc")

# what it says about the seed
n = sum(1 for line in (repo / "templates/seeds/foundation/notes.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
names = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen".split()
if n >= len(names) or f"{names[n]} short notes" not in flat: bad.append(f"the doc does not say the seed has {n} notes")
if len(re.findall(r"agilemeshnet/[a-z]+-seed", doc)) != 1: bad.append("the source is not credited exactly once")

words = len(doc.split())
print(f"doc: {len(paths)} paths, {len(steps)} test steps, {len(cmds)} commands, {len(funcs)} functions, {words} words")
print(f"in_banana={doc.count('**In Banana:**')} not_yet={doc.count('**Not yet:**') + doc.count('Not in Banana yet')}")
for heading in ["## The standpoint in one line", "## What exists", "## How it comes to know", "## How it scales",
                "## The point", "## Questions developers ask", "## Lineage"]:
    if heading not in doc: bad.append(f"missing section: {heading}")
for q in ["Why can't I delete a note?", "Why two dates?", "Why a graph", "Why no model calls?",
          "What if I need something gone?", "Does it work with my model?"]:
    if q not in doc: bad.append(f"missing question: {q}")
print("readable=" + ("yes" if words <= 3000 else "no"))
print("\n".join(bad) if bad else "nothing missing")
