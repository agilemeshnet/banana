#!/bin/bash
# Stage 4 test: the skills, a dream and a bookend, the wake text of the next session, and notes
# placed into a Vista lattice by themselves. The session is made up (a walking holiday), and the
# test plays the assistant's part: it runs the commands that templates/skills/dream/SKILL.md and
# templates/skills/bookend/SKILL.md tell the assistant to run.
#
# Run it only against a fresh, EMPTY throwaway runtime that has the 4D layer. To prove the Python
# fetch as well, make that runtime with only Apple's Python on the PATH:
#   env -u BANANA_PYTHON PATH=/usr/bin:/bin:/usr/sbin:/sbin BANANA_RUNTIME=/path/to/empty-test-runtime ./install.sh
#   BANANA_RUNTIME=/path/to/empty-test-runtime tests/stage4.sh /path/to/empty/work/folder
# tests/stage1.sh, stage2.sh and stage3.sh each want a fresh runtime of their own.
set -u
[ -n "${BANANA_RUNTIME:-}" ] || { echo "Set BANANA_RUNTIME to a throwaway runtime folder first."; exit 1; }
WORK="${1:?give a work folder for the test files}"
HERE="$(cd -P "$(dirname "$0")" && pwd)"
B="$(cd -P "$HERE/.." && pwd)/bin/banana"
PY="$BANANA_RUNTIME/venv/bin/python"
NOTES="$HERE/fixtures/notes.jsonl"
export PYTHONDONTWRITEBYTECODE=1
export BANANA_TZ=UTC              # so the times this test expects do not depend on where it runs
export BANANA_VOICE=off           # nothing is spoken
mkdir -p "$WORK"
STAMP="$(date +%H%M%S)"
HOME_DIR="$WORK/fern-home-$STAMP"
LOG="$BANANA_RUNTIME/logs/hooks.jsonl"
PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); echo "PASS  $1"; }
no() { FAIL=$((FAIL + 1)); echo "FAIL  $1"; }
expect() { if printf '%s' "$3" | grep -qF -- "$2"; then ok "$1"; else no "$1 (wanted: $2)"; printf '%s\n' "$3" | sed 's/^/      /'; fi; }
refuse() { if printf '%s' "$3" | grep -qF -- "$2"; then no "$1 (found: $2)"; else ok "$1"; fi; }
before() {  # before "name" "first text" "later text" "output": the first must appear on an earlier line
  local a b
  a="$(printf '%s\n' "$4" | grep -nF -- "$2" | head -1 | cut -d: -f1)"
  b="$(printf '%s\n' "$4" | grep -nF -- "$3" | head -1 | cut -d: -f1)"
  if [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]; then ok "$1"; else no "$1 (lines: '${a:-none}' and '${b:-none}')"; fi
}
session() { SID="test-s4-$1-$STAMP"; T="$WORK/transcript-s4-$1-$STAMP.jsonl"; : > "$T"; }
row() { "$PY" "$HERE/fake_transcript.py" "$T" "$@"; }
hook() {  # hook NAME 'extra json fields'
  printf '{"session_id": "%s", "transcript_path": "%s", "cwd": "%s", "hook_event_name": "x"%s}' "$SID" "$T" "$HOME_DIR" "${2:+, $2}" | "$B" hook "$1"
}
run() { OUT="$("$B" "$@" 2>&1)"; RC=$?; }
note_id() { printf '%s' "$1" | sed -n 's/.* id \(note:[^ ]*\).*/\1/p' | head -1; }
count() { "$B" cypher "$1" 2>&1 | head -1; }

N="$(count "MATCH (n) WHERE n:Passage OR n:Engram OR n:Vista OR n:VistaLattice OR n:Session RETURN count(n) AS n")"
[ "$N" = '{"n": 0}' ] || { echo "This runtime is not empty ($N). Stage 4 needs a fresh one."; exit 1; }

echo "--- 0. the runtime: version, doctor, and the Python it runs on"
run --version; echo "$OUT"
expect "the version is 0.6.0" "banana 0.6.0" "$OUT"
run doctor; echo "$OUT" | grep -E "Python|4D|All good|problem"
expect "doctor: the recall engine imports" "the recall engine imports (willow-substrate" "$OUT"
expect "doctor is all green on an empty memory" "All good." "$OUT"
APPLE="$(/usr/bin/python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo none)"
VENV="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if [ -f "$BANANA_RUNTIME/state/python-fetched" ]; then
  echo "Apple's Python here is $APPLE; the runtime's is $VENV; fetched: $(cat "$BANANA_RUNTIME/state/python-fetched")"
  expect "install.sh fetched a standalone Python 3.12 into the runtime" "3.12." "$(cat "$BANANA_RUNTIME/state/python-fetched")"
  expect "the runtime's environment is built on it" "3.12" "$VENV"
  OUT2="$("$PY" -c 'import sys; print(sys.base_prefix)')"; echo "$OUT2"
  expect "that Python lives inside BANANA_RUNTIME" "$(cd -P "$BANANA_RUNTIME" && pwd)/python" "$(cd -P "$OUT2" && pwd)"
  expect "doctor names it as Banana's own" "(Banana's own, in the runtime folder)" "$OUT"
  [ -f "$BANANA_RUNTIME/vendor/vista/mint_buckets.py" ] && ok "the 4D layer installed on it: the Vista mint code is there" || no "the Vista mint code is there"
  OUT2="$("$PY" -c 'import numpy, sklearn, willow_substrate.backends.brain; print("4D imports fine")' 2>&1)"
  expect "the 4D layer installed on it: engine, numpy and scikit-learn import" "4D imports fine" "$OUT2"
else
  echo "NOTE  this runtime was not made by the Python fetch (Apple's Python here is $APPLE, the runtime's is $VENV)."
  echo "      To test the fetch, make the runtime as the header of this file says. Not counted."
fi

echo "--- 1. banana init copies the skills, and each one parses"
OUT="$("$B" init "$HOME_DIR" --name Fern --user "A keen walker who plans one long walk a year." --purpose "Keep track of walks, kit and plans." 2>&1)"; echo "$OUT"
for s in dream bookend recall; do
  [ -f "$HOME_DIR/.claude/skills/$s/SKILL.md" ] && ok "init copied the $s skill" || no "init copied the $s skill"
done
OUT="$("$PY" - "$HOME_DIR/.claude/skills" "$HERE/.." "$B" <<'PY_END'
import re, sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])
from banana import cli
commands = set()
for action in cli.parser()._subparsers._group_actions:
    commands |= set(action.choices)
for f in sorted(Path(sys.argv[1]).glob("*/SKILL.md")):
    text = f.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        print(f"{f.parent.name}: NO FRONTMATTER"); continue
    meta = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line and not line.startswith(" "))
    name, desc = meta.get("name", "").strip(), meta.get("description", "").strip()
    used = set(re.findall(re.escape(sys.argv[3]) + r" ([a-z0-9]+)", m.group(2)))
    unknown = sorted(used - commands)
    print(f"{f.parent.name}: name={name} matches_folder={name == f.parent.name} description_chars={len(desc)} "
          f"body_lines={len(m.group(2).splitlines())} commands={','.join(sorted(used))} unknown={unknown or 'none'} "
          f"placeholders={'{{' in text} dashes={chr(8212) in text}")
PY_END
)"; echo "$OUT"
for s in dream bookend recall; do
  LINE="$(printf '%s\n' "$OUT" | grep "^$s: ")"
  expect "$s: frontmatter parses, and the name matches its folder" "name=$s matches_folder=True" "$LINE"
  refuse "$s: it has a description" "description_chars=0 " "$LINE"
  expect "$s: every banana command it names exists" "unknown=none" "$LINE"
  expect "$s: no placeholder left behind" "placeholders=False" "$LINE"
done
expect "the dream skill writes through remember, supersede and engram" "commands=engram,recall,remember,supersede,vista" "$OUT"
expect "the dream skill quotes the engram rule" "the working solution is" "$(cat "$HOME_DIR/.claude/skills/dream/SKILL.md")"
expect "the recall skill says what to say when nothing is there" "I don't have that" "$(cat "$HOME_DIR/.claude/skills/recall/SKILL.md")"
expect "the rule file names the skills" "/bookend" "$(cat "$HOME_DIR/CLAUDE.md")"
MD_AT_START="$(cd "$WORK" && find . -name '*.md' | sort)"
touch "$WORK/marker-$STAMP"; sleep 1

echo "--- 2. a made-up session, then a dream: notes, a correction and an engram"
# What the memory held before the session: a budget and a pair of boots.
OLD="$("$B" remember "The budget for this year's walking holiday is 600 pounds, all in." --when 2026-01-15 --title "Holiday budget" --kind decision --topic holiday 2>&1)"; echo "$OLD"
OLD_ID="$(note_id "$OLD")"
run remember "The old leather boots leak at the left toe. New ones were bought on 10 February: Scarpa, size 43, 165 pounds." --when 2026-02-10 --title "Walking boots" --kind event --topic boots
session one
hook session-start '"source": "startup"' >/dev/null
row user "I want to settle this year's walking holiday. It is between the coast path and the hill circuit."
row assistant "Tell me what matters most and we can weigh them."
row user "A week, in May. The coast path is 96 miles with a village every night. The hill circuit is 70 miles but two nights are wild camps and I do not want to carry a tent."
row assistant "Then the hill circuit costs you a tent and a heavier pack. The coast path has a train at both ends, too."
row user "The inns on the coast are dearer though. I worked it out: 750 pounds, not the 600 I planned."
row assistant "So the budget goes up to 750 if you take the coast path."
row user "Yes. Decided: we go with the coast path, 9 to 16 May, and the budget is 750 pounds. I still need to book the first two inns."
row assistant "Settled: the coast path, 9 to 16 May, 750 pounds. Booking the first two inns is still open."
hook stop '"last_assistant_message": "Settled: the coast path, 9 to 16 May, 750 pounds. Booking the first two inns is still open."'
OUT="$(count "MATCH (:Session {session_id: '$SID'})-[:CONTAINS_TURN]->(t:ConversationTurn) RETURN count(t) AS turns")"
expect "the session's eight turns are in the graph" '"turns": 8' "$OUT"

# The dream, step 2: one note per thing learned, each with --when.
D1="$("$B" remember "The coast path is 96 miles, walked in a week, with a village and an inn every night and a train at both ends." --when now --title "Coast path: the facts" --kind fact --topic holiday 2>&1)"; echo "$D1"
D2="$("$B" remember "The hill circuit is 70 miles, but two of its nights are wild camps, which means carrying a tent." --when now --title "Hill circuit: the facts" --kind fact --topic holiday 2>&1)"; echo "$D2"
D3="$("$B" remember "No tent on a walking holiday: a route that needs wild camping is ruled out." --when now --title "No tent" --kind preference --topic holiday 2>&1)"; echo "$D3"
D4="$("$B" remember "The walking holiday is booked in for 9 to 16 May 2026." --when now --title "Holiday dates" --kind decision --topic holiday 2>&1)"; echo "$D4"
for d in "$D1" "$D2" "$D3" "$D4"; do expect "the dream wrote a note" "remembered: " "$d"; done
OUT="$("$B" remember "A note with no time." --title "Undated" 2>&1)"
expect "a dream note without --when is refused" "--when" "$OUT"
# Step 3: supersede what changed.
run supersede "$OLD_ID" "The budget for this year's walking holiday is 750 pounds, all in. It was 600 until the coast path's inns were priced." --when now --reason "the coast path's inns cost more"; echo "$OUT"
expect "the dream superseded the old budget" "version 2 is now current" "$OUT"
# Step 4: the discussion settled, so it ends in an engram, over its notes and the deciding turn.
TURN="$("$B" cypher "MATCH (t:ConversationTurn {session_id: '$SID', role: 'user'}) WHERE t.content CONTAINS 'we go with the coast path' RETURN t.turn_id AS id" | sed -n 's/.*"id": "\([^"]*\)".*/\1/p' | head -1)"
ANSWER="This year's walking holiday is the coast path: 96 miles in a week, 9 to 16 May 2026, an inn every night, on a budget of 750 pounds. The hill circuit is ruled out because it needs a tent."
run engram compose --name holiday-route --title "Which walk this year" --text "$ANSWER" --settled now --topic holiday --turn "$TURN"; echo "$OUT"
expect "the dream composed an engram over the discussion" "settles 5 notes and 1 conversation turn" "$OUT"
expect "it is the working answer" "holiday-route v1 is now the working answer" "$OUT"
# An older question, settled long ago but only written up now: saved later, settled earlier.
run engram compose --name boots-choice --title "Which boots" --text "The Scarpa boots, size 43, replace the leaking leather pair." --settled "2026-02-10 15:00" --topic boots; echo "$OUT"
expect "a second engram, settled in February" "settled 10 Feb 2026 15:00" "$OUT"
# Step 5: place the new notes. There is no lattice, and a dream never mints one.
run vista assign; echo "$OUT"
expect "vista assign says there is no lattice, and makes none" "There is no Vista lattice yet" "$OUT"
# The identity notes and the Foundation's notes (planted by init) are not the session's, so they are left out.
OUT="$("$B" cypher "MATCH (p:Passage) WHERE NOT p.kind IN ['identity', 'foundation'] RETURN count(p) AS notes, sum(CASE WHEN p.origin = 'graph' THEN 1 ELSE 0 END) AS graph_born, sum(CASE WHEN p.ts IS NOT NULL AND p.written_at IS NOT NULL THEN 1 ELSE 0 END) AS two_times, sum(CASE WHEN p.status = 'current' THEN 1 ELSE 0 END) AS current" 2>&1)"; echo "$OUT"
expect "every note is a graph-born passage with both its times; the old budget is kept" '"notes": 7, "graph_born": 7, "two_times": 7, "current": 6' "$OUT"

echo "--- the bookend: one summary note, then the session ends"
SUMMARY="Done: weighed the coast path against the hill circuit for this year's walking holiday. Decided: the coast path, 9 to 16 May 2026, budget raised to 750 pounds (engram holiday-route). Open: book the first two inns."
BK="$("$B" remember "$SUMMARY" --when now --kind summary --title "Session summary: the walking holiday is settled" --topic session 2>&1)"; echo "$BK"
expect "the bookend wrote a summary note" "remembered: Session summary: the walking holiday is settled" "$BK"
hook session-end '"reason": "prompt_input_exit"'; RC=$?
[ "$RC" = "0" ] && ok "session-end hook exits 0" || no "session-end hook exits 0"
tail -1 "$LOG"
expect "session-end looked for a lattice and found none" '"vista": "no lattice"' "$(tail -1 "$LOG")"
OUT="$(count "MATCH (n) WHERE n:VistaLattice OR n:Vista RETURN count(n) AS minted")"
expect "nothing minted a lattice by itself" '"minted": 0' "$OUT"

echo "--- no Markdown: the dream and the bookend wrote to the graph only"
NEW_MD="$(find "$WORK" "$BANANA_RUNTIME" -name '*.md' -newer "$WORK/marker-$STAMP" 2>/dev/null)"
[ -z "$NEW_MD" ] && ok "no .md file was written anywhere in the work folder or the runtime" || { no "no .md file was written"; echo "$NEW_MD"; }
MD_NOW="$(cd "$WORK" && find . -name '*.md' | sort)"; echo "$MD_NOW"
[ "$MD_NOW" = "$MD_AT_START" ] && ok "the work folder holds the same .md files as straight after init" || no "the work folder holds the same .md files as straight after init"
OTHER="$(printf '%s\n' "$MD_NOW" | grep -v -e '/CLAUDE\.md$' -e '/\.claude/skills/[a-z]*/SKILL\.md$')"
[ -z "$OTHER" ] && ok "they are only the user's CLAUDE.md and the three skill files init put there" || { no "only CLAUDE.md and the skill files"; echo "$OTHER"; }
[ "$(printf '%s\n' "$MD_NOW" | grep -c .)" = "4" ] && ok "four in all: CLAUDE.md, dream, bookend, recall" || no "four in all"

echo "--- 3. the next session's wake shows the summary and the latest engram"
session two
OUT="$(hook session-start '"source": "startup"')"; echo "$OUT"
expect "wake names the assistant" "You are Fern" "$OUT"
expect "wake has the working answers" "## Working answers (the latest engrams, newest first)" "$OUT"
expect "wake shows the holiday engram, with when it settled" "Which walk this year (holiday-route v1): This year's walking holiday is the coast path" "$OUT"
before "newest first by when it settled, not when it was saved" "Which walk this year" "Which boots" "$OUT"
expect "wake has the last session summary" "## The last session summary" "$OUT"
expect "wake shows what was left open" "Open: book the first two inns." "$OUT"
before "the working answers come before the recent notes" "## Working answers" "## Most recent notes" "$OUT"
[ "$(printf '%s\n' "$OUT" | grep -c "Session summary: the walking holiday is settled")" = "1" ] && ok "the summary is shown once, not again among the recent notes" || no "the summary is shown once"
refuse "the summarised session is not called unsummarised" "has no summary" "$OUT"
refuse "the superseded budget is not shown" "is 600 pounds, all in." "$OUT"
run wake
expect "banana wake by hand shows the same" "## The last session summary" "$OUT"
# The second session is short and ends without a bookend. The third wake says so.
row user "Quick one: remind me to buy blister plasters before May."
row assistant "Noted: blister plasters before May."
hook stop '"last_assistant_message": "Noted: blister plasters before May."'
hook session-end '"reason": "prompt_input_exit"'
session three
OUT="$(hook session-start '"source": "startup"')"; echo "$OUT" | grep -A2 "has no summary"
expect "a session that ended without a bookend is named as such" "has no summary, so the one above is older." "$OUT"
expect "and its last words are shown" "the user's last words then: Quick one: remind me to buy blister plasters" "$OUT"
expect "the older summary is still shown" "Open: book the first two inns." "$OUT"

echo "--- 4. Vista: nothing mints by itself; once a lattice exists, new notes are placed by themselves"
OUT="$("$PY" "$HERE/load_corpus.py" "$NOTES" 2>&1)"; echo "$OUT"
expect "the made-up corpus loaded" "new notes" "$OUT"
run vista status; echo "$OUT"
expect "enough notes to mint, and still no lattice" "enough to mint one" "$OUT"
hook session-end '"reason": "other"'
hook session-start '"source": "startup"' >/dev/null
OUT="$(count "MATCH (n) WHERE n:VistaLattice OR n:Vista RETURN count(n) AS minted")"
expect "with enough notes, the hooks still mint nothing" '"minted": 0' "$OUT"
run vista mint; echo "$OUT" | tail -3
expect "a lattice minted by hand" "minted: lattice notes-" "$OUT"
LATTICE="$("$B" cypher "MATCH (l:VistaLattice {status: 'current'}) RETURN l.id AS id" | head -1)"; echo "$LATTICE"
N1="$("$B" remember "Blister plasters and a spare pair of laces go in the top pocket of the pack." --when now --title "Top pocket kit" --kind fact --topic holiday 2>&1)"
run vista status
expect "a note written after the mint is waiting" "1 note written since have no blob yet" "$OUT"
hook session-end '"reason": "prompt_input_exit"'
tail -1 "$LOG"
expect "session-end placed it by itself" '"vista": "placed 1"' "$(tail -1 "$LOG")"
OUT="$("$B" cypher "MATCH (p:Passage {id: '$(note_id "$N1")'})-[m:MEMBER_OF]->(v:PassageVista) RETURN count(v) AS blobs, m.assigned AS how" 2>&1)"; echo "$OUT"
expect "the new note sits in a blob of the existing lattice" '"blobs": 1, "how": "incremental"' "$OUT"
run vista status
refuse "nothing is waiting any more" "have no blob yet" "$OUT"
run remember "The first inn on the coast path, the Anchor at Saltby, is booked for 9 May." --when now --title "First inn booked" --kind event --topic holiday
OUT="$(BANANA_VISTA_AUTO=off hook session-end '"reason": "other"'; tail -1 "$LOG")"
expect "BANANA_VISTA_AUTO=off leaves it alone" '"vista": "off"' "$OUT"
run vista assign; echo "$OUT"
expect "banana vista assign places it by hand" "assign: 1 note placed in lattice" "$OUT"
run remember "The second inn, the Ship at Marrow Cove, is booked for 10 May." --when now --title "Second inn booked" --kind event --topic holiday
session four
hook session-start '"source": "startup"' >/dev/null
tail -1 "$LOG"
expect "session-start places a waiting note too" '"vista": "placed 1"' "$(tail -1 "$LOG")"
OUT="$(count "MATCH (l:VistaLattice) RETURN count(l) AS lattices")"
expect "three notes placed, and still only the one lattice" '"lattices": 1' "$OUT"
expect "it is the same lattice that was minted by hand" "$LATTICE" "$("$B" cypher "MATCH (l:VistaLattice {status: 'current'}) RETURN l.id AS id" | head -1)"

echo "--- 5. recall after the dream, and the usual guarantees"
Q="Coast path or hill circuit: which did we choose for the holiday?"
run 4d ask "$Q" --limit 3; echo "$OUT" | head -8
expect "4d ask leads with the dream's engram" "[engram holiday-route v1: the working answer, read alone]" "$OUT"
refuse "the session summary does not stand in front of it" "o Session summary" "$OUT"
run 4d ask "$Q" --limit 3 --layer summary
expect "the summary is still there when asked for by name" "o Session summary: the walking holiday is settled" "$OUT"
run 4d back "$Q"; echo "$OUT" | sed -n 3,4p
expect "4d back starts from the engram" "working answer, the latest engram: Which walk this year (v1" "$OUT"
run 4d slice today --layer summary
expect "and 4d slice shows it in its place in time" "Session summary: the walking holiday is settled" "$OUT"
run recall "how much is the holiday budget" -k 1 --history
expect "plain recall finds the corrected budget" "750 pounds" "$OUT"
expect "and --history shows the old one" "earlier, version 1" "$OUT"
run doctor; echo "$OUT" | grep -E "4D|All good|problem"
expect "doctor is all green" "All good." "$OUT"
OUT="$("$B" cypher "MATCH (n) DETACH DELETE n" 2>&1)"
expect "the memory is still append-only" "Refused" "$OUT"
NEW_MD="$(find "$WORK" "$BANANA_RUNTIME" -name '*.md' -newer "$WORK/marker-$STAMP" 2>/dev/null)"
[ -z "$NEW_MD" ] && ok "still no .md file written anywhere, at the end of the whole test" || { no "still no .md file written"; echo "$NEW_MD"; }
refuse "no hook failed along the way" '"status": "failed"' "$(cat "$LOG")"

echo
echo "Stage 4: $PASS passed, $FAIL failed"
[ "$FAIL" = "0" ]
