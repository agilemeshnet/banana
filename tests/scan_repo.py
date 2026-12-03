#!/usr/bin/env python3
"""Scan every file of the repo for things that must never be in it.

  scan_repo.py REPO

Counts lines with: characters outside plain ASCII, long dashes, personal or project names,
private paths, home or tailnet or mail addresses, words about health, and anything shaped like
a key or a password (Banana's own scrubber does that part). Called by tests/seed.sh (step 10).
"""
import re, subprocess, sys
from pathlib import Path
repo = Path(sys.argv[1])
sys.path.insert(0, str(repo))
from banana import scrub
try:
    listed = subprocess.run(["git", "-C", str(repo), "ls-files", "-co", "--exclude-standard"],
                            capture_output=True, text=True, check=True).stdout.split("\n")
    files = [repo / f for f in listed if f.strip()]
except Exception:
    files = []
if not files:      # not a git checkout: every file outside the folders git would ignore
    skip = {".git", ".cleanroom", "__pycache__", "venv", ".venv"}
    files = [p for p in repo.rglob("*") if p.is_file() and not (set(p.relative_to(repo).parts) & skip)]
files = sorted(p for p in files if p.is_file())

def j(*parts):     # the words are joined here so that this file does not contain them itself
    return "".join(parts)

NAMES = re.compile(r"\b(" + "|".join([j("Pe", "ter"), j("Coo", "per"), j("Tor", "lock"), j("Elli", "ott")]) + r")\b", re.I)
PROJECT = re.compile(j("wil", "low"), re.I)
ALLOWED = re.compile("|".join([j("wil", "low[-_]substrate"), j("wil", "low-seed"), j("WIL", "LOW_ALLOW_VOYAGE")]), re.I)
PATHS = re.compile("/" + j("Vol", "umes") + "/|/" + j("Us", "ers") + "/")
ADDRESSES = re.compile(r"\.ts\.net|\b100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+|\b192\.168\.\d+\.\d+|\b10\.\d+\.\d+\.\d+"
                       r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")
HEALTH = re.compile(r"\b(" + "|".join([j("hosp", "ital"), j("dem", "entia"), j("diag", r"nos\w*"), j("consul", "tant"),
                                         j("medi", "cation"), j("sur", "gery"), j("ill", "ness")]) + r")\b", re.I)
FAKE = re.compile(r"FAKE|dummy|hunter2|change-me|example", re.I)
# banana/recall4d.py prints a middle dot between the parts of a line; that was there before this stage.
MIDDLE_DOT_ONLY = {"banana/recall4d.py"}

def shaped_like_a_secret(line):
    """The scrubber's own shapes. A NAME=value pair counts only when the value is a literal:
    code such as PASSWORD=${VALUE} or tokens = int(x) names a secret without holding one."""
    if any(rx.search(line) for rx in scrub.SECRET_RES) or scrub.URI_CREDS.search(line):
        return True
    for m in scrub.KEYED_SECRET.finditer(line):
        value = m.group(4)
        if not re.search(r"[${(\[]", value) and (re.search(r"\d", value) or len(value) >= 16):
            return True
    return False


found = {k: [] for k in ("non-ascii", "em dash", "names", "paths", "addresses", "health", "secrets")}
for p in files:
    rel = str(p.relative_to(repo))
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        found["non-ascii"].append(f"{rel}: not text"); continue
    for n, line in enumerate(text.splitlines(), 1):
        at = f"{rel}:{n}"
        odd = {c for c in line if ord(c) > 127}
        if rel in MIDDLE_DOT_ONLY:
            odd -= {chr(183)}
        if odd: found["non-ascii"].append(at)
        if chr(8212) in line or chr(8211) in line: found["em dash"].append(at)
        if NAMES.search(line): found["names"].append(at)
        if PROJECT.search(ALLOWED.sub("", line)): found["names"].append(at)
        if PATHS.search(line): found["paths"].append(at)
        if ADDRESSES.search(line): found["addresses"].append(at)
        if HEALTH.search(line): found["health"].append(at)
        if shaped_like_a_secret(line) and not FAKE.search(line): found["secrets"].append(at)
credit = [str(p.relative_to(repo)) for p in files if j("wil", "low-seed") in p.read_text(encoding="utf-8", errors="replace")]
print(f"scanned {len(files)} files")
for k, v in found.items():
    print(f"{k}: {len(v)}" + ("  " + ", ".join(v[:8]) if v else ""))
print("credit: " + ",".join(credit))
