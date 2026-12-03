#!/bin/bash
# Stage 3 test: the 4D memory. Two times and landmarks, engrams, Vista, 4D recall and the 4d
# feeder, on an empty memory, then about ten notes, then the whole made-up corpus in
# tests/fixtures. Run it only against a fresh, EMPTY throwaway runtime that has the 4D layer
# (install.sh with Python 3.10 or newer), because it starts from an empty memory and fills it:
#   BANANA_RUNTIME=/path/to/empty-test-runtime tests/stage3.sh /path/to/empty/work/folder
# tests/stage1.sh and tests/stage2.sh want a fresh runtime of their own.
set -u
[ -n "${BANANA_RUNTIME:-}" ] || { echo "Set BANANA_RUNTIME to a throwaway runtime folder first."; exit 1; }
WORK="${1:?give a work folder for the test files}"
HERE="$(cd -P "$(dirname "$0")" && pwd)"
B="$HERE/../bin/banana"
PY="$BANANA_RUNTIME/venv/bin/python"
NOTES="$HERE/fixtures/notes.jsonl"
QUESTIONS="$HERE/fixtures/questions.jsonl"
export PYTHONDONTWRITEBYTECODE=1
export BANANA_TZ=UTC              # so the times this test expects do not depend on where it runs
mkdir -p "$WORK"
STAMP="$(date +%H%M%S)"
SID="test-4d-$STAMP"
T="$WORK/transcript-4d-$STAMP.jsonl"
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
row() { "$PY" "$HERE/fake_transcript.py" "$T" "$@"; }
hook() {  # hook NAME 'extra json fields'
  printf '{"session_id": "%s", "transcript_path": "%s", "cwd": "%s", "hook_event_name": "x"%s}' "$SID" "$T" "$WORK" "${2:+, $2}" | "$B" hook "$1"
}
run() { OUT="$("$B" "$@" 2>&1)"; RC=$?; }

[ -f "$NOTES" ] && [ -f "$QUESTIONS" ] || { echo "The test corpus is missing: $NOTES and $QUESTIONS"; exit 1; }
N="$("$B" cypher "MATCH (n) WHERE n:Passage OR n:Engram OR n:Vista OR n:Landmark RETURN count(n) AS n" 2>&1 | head -1)"
[ "$N" = '{"n": 0}' ] || { echo "This runtime is not empty ($N). Stage 3 needs a fresh one."; exit 1; }

echo "--- 0. the 4D layer is installed"
run doctor; echo "$OUT" | grep -E "4D|Feeder|All good|problem"
expect "doctor: the recall engine imports" "the recall engine imports (willow-substrate" "$OUT"
expect "doctor: the Vista mint code is present, and no lattice yet" "mint code present; no lattice yet, as expected: 0 notes" "$OUT"
expect "doctor: no engrams yet" "no engrams yet" "$OUT"
expect "doctor is all green on an empty memory" "All good." "$OUT"

echo "--- 1. an empty memory: every command runs and says there is nothing yet"
run 4d ask "which shed did I choose"; echo "$OUT"
[ "$RC" = "0" ] && ok "ask exits 0" || no "ask exits 0"
expect "ask says the memory is empty" "The memory is empty so far" "$OUT"
run 4d back "which shed did I choose"
[ "$RC" = "0" ] && ok "back exits 0" || no "back exits 0"
expect "back says the memory is empty" "The memory is empty so far" "$OUT"
run 4d slice "last week"; echo "$OUT"
[ "$RC" = "0" ] && ok "slice exits 0" || no "slice exits 0"
expect "slice says the memory is empty" "The memory is empty so far" "$OUT"
run 4d eval "$QUESTIONS"; echo "$OUT"
[ "$RC" = "0" ] && ok "eval exits 0" || no "eval exits 0"
expect "eval says there is nothing to measure against" "nothing to measure against" "$OUT"
run vista status
expect "vista status: no lattice, and why" "a lattice needs about 50" "$OUT"
run engram list
expect "engram list: none yet" "No engrams yet" "$OUT"
run landmark list
expect "landmark list: the register is empty" "The landmark register is empty" "$OUT"
refuse "no Python error anywhere so far" "Traceback" "$OUT"

echo "--- 2. about ten notes: still sensible, and the Vista mint refuses"
OUT="$("$PY" "$HERE/load_corpus.py" "$NOTES" --limit 10 2>&1)"; echo "$OUT"
expect "ten notes loaded" "10 new notes" "$OUT"
run 4d ask "how much is the rent for the plot" --limit 3; echo "$OUT"
expect "ask finds the right note first" "1. o Allotment rent" "$OUT"
expect "every answer carries its age" "months ago" "$OUT"
expect "ask says plainly what is not there yet" "no Vista lattice yet, so notes are not grouped; no engram composed yet" "$OUT"
run 4d back "what happened when the plot was cleared"; echo "$OUT"
expect "back gives a working answer without an engram" "working answer (no engram is composed for this yet)" "$OUT"
expect "back found the clearing day" "First clearing day" "$OUT"
run 4d slice "Jul 2025"; echo "$OUT"
expect "slice shows July 2025" "Sat 5 Jul 2025" "$OUT"
expect "slice shows a note dated to the minute at its time" "09:30  stated    First clearing day" "$OUT"
refuse "slice leaves June out" "Bike bought" "$OUT"
run 4d eval "$QUESTIONS"
[ "$RC" = "0" ] && ok "eval runs on ten notes" || no "eval runs on ten notes"
expect "eval reports hit rates on ten notes" "hit@1" "$OUT"
run vista mint; echo "$OUT"
[ "$RC" != "0" ] && ok "vista mint exits non-zero" || no "vista mint exits non-zero"
expect "vista mint refuses" "Not minting: there are only 10 notes" "$OUT"
expect "and says why" "Clustering so few would make nearly every note a blob of its own" "$OUT"
OUT="$("$B" cypher "MATCH (v:Vista) RETURN count(v) AS blobs" 2>&1)"
expect "nothing was minted" '"blobs": 0' "$OUT"
run remember "After the first clearing day the rhubarb crown was fed with a barrow of manure." --when unknown --title "Rhubarb fed" --topic allotment
run landmark add "First clearing day" 2025-07-05 --alias "first clearing day"; echo "$OUT"
expect "a landmark is added" "landmark added: First clearing day, 5 Jul 2025" "$OUT"
expect "a note with no date gains an inferred earliest date" "1 gained an inferred earliest date" "$OUT"
run landmark check; echo "$OUT"
expect "landmark check runs, no conflicts" "named    2  hard   0" "$OUT"
run times; echo "$OUT"
expect "the two times are reported" "inferred 9.1%" "$OUT"

echo "--- 3. the full corpus: lattice, engram, ask, back, eval"
OUT="$("$PY" "$HERE/load_corpus.py" "$NOTES" 2>&1)"; echo "$OUT"
expect "the rest of the corpus loaded, with its corrections" "7 corrections, 10 already there" "$OUT"
run vista mint; echo "$OUT"
[ "$RC" = "0" ] && ok "vista mint exits 0" || no "vista mint exits 0"
expect "the lattice is minted" "minted: lattice notes-" "$OUT"
run vista status; echo "$OUT"
expect "vista status shows the lattice" "blobs (" "$OUT"
TEXT1="The shed for the plot is Wilf's second-hand 6 by 4 shiplap shed, bought for 60 pounds. The roof gets new felt and one floor panel is replaced, inside a total budget of 120 pounds. It sits on paving slabs laid on sand, because concrete is not allowed on the site. The new timber shed and the metal shed are ruled out."
run engram compose --name shed-choice --title "Which shed, and why" --text "$TEXT1" --settled "2026-03-01 11:00" --topic shed --dry-run
expect "a dry run writes nothing" "dry run: nothing written" "$OUT"
run engram compose --name shed-choice --title "Which shed, and why" --text "$TEXT1" --settled "2026-03-01 11:00" --topic shed; echo "$OUT"
expect "the engram is composed over the shed discussion" "settles 8 notes" "$OUT"
expect "it is the working answer" "shed-choice v1 is now the working answer" "$OUT"
OUT="$("$B" cypher "MATCH (e:Engram) OPTIONAL MATCH (e)-[d:DERIVED_FROM]->(p:Passage) RETURN e.agent AS agent, e.ts AS settled, left(e.constituents, 2) AS starts, e.constituents = toString(e.constituents) AS one_string, count(d) AS links" 2>&1)"; echo "$OUT"
expect "the engram label is the neutral setting" '"agent": "composed-engram"' "$OUT"
expect "settled is event time in UTC, not the time it was saved" '"settled": "2026-03-01T11:00:00Z"' "$OUT"
expect "constituents is one JSON string, not a list" '"starts": "[\"", "one_string": true' "$OUT"
expect "it links down to its eight notes" '"links": 8' "$OUT"
run 4d ask "Which shed did I go for in the end?" --limit 3; echo "$OUT"
expect "ask leads with the engram" "1. # Which shed, and why   [engram shed-choice v1: the working answer, read alone]" "$OUT"
expect "the engram says when it settled" "settled 1 Mar 2026 11:00" "$OUT"
expect "and what is under it" "under it: 8 notes" "$OUT"
run 4d back "Which shed did I go for in the end?"; echo "$OUT"
expect "back starts from the latest engram" "working answer, the latest engram: Which shed, and why (v1" "$OUT"
before "back walks what it settles newest first (decision before inspection)" "Shed decision" "Wilf's shed inspected" "$OUT"
before "newest first (inspection before the first option)" "Wilf's shed inspected" "Shed option: new timber" "$OUT"
before "newest first (options before the need)" "Shed option: new timber" "Shed needed" "$OUT"
expect "back says it is the first in its chain" "the first engram in its chain" "$OUT"

TEXT2="The shed on plot 14 is Wilf's second-hand 6 by 4 shiplap shed, bought for 60 pounds and mended inside a total budget of 120 pounds. It went up on Saturday 21 March 2026, a week later than planned because of rain, and stands on the slab base by the rhubarb."
run engram compose --name shed-choice --title "The shed is up" --text "$TEXT2" --settled 2026-03-21 --topic shed --note "Shed up"; echo "$OUT"
expect "new information makes version 2, and version 1 is kept" "replaces v1, which is kept" "$OUT"
OUT="$("$B" cypher "MATCH (n:Engram)-[:SUPERSEDES]->(o:Engram) RETURN n.version AS new, o.version AS old, n.ts > o.ts AS settled_later" 2>&1)"; echo "$OUT"
expect "SUPERSEDES runs from new to old, and the new one settled later" '"new": 2, "old": 1, "settled_later": true' "$OUT"
run engram compose --name shed-choice --title "An earlier thought" --text "A different answer." --settled 2026-03-05 --topic shed; echo "$OUT"
expect "a replacement that settled earlier is refused" "a replacement must settle later" "$OUT"
run 4d ask "Which shed did I go for in the end?" --limit 3
expect "ask now leads with version 2, alone" "1. # The shed is up   [engram shed-choice v2: the working answer, read alone]" "$OUT"
refuse "version 1 is not shown beside it" "engram shed-choice v1" "$OUT"
run 4d back "Which shed did I go for in the end?"; echo "$OUT"
before "back walks the chain: version 2, then the engram it replaced" "the latest engram: The shed is up (v2" "the engram it replaced: Which shed, and why (v1" "$OUT"
before "version 2 settles the shed going up, newest first" "Shed up" "Shed decision" "$OUT"
run engram show shed-choice
expect "engram show lists both versions" "v1 (replaced by the one above)" "$OUT"
run 4d slice "Mar 2026" --layer engram; echo "$OUT"
expect "slice places both engrams by when they settled" "11:00  engram    Which shed, and why" "$OUT"

echo "--- eval: plain meaning search against 4D, on questions written by someone else"
run 4d eval "$QUESTIONS"; echo "$OUT"
[ "$RC" = "0" ] && ok "eval exits 0" || no "eval exits 0"
expect "eval reports plain meaning search" "plain meaning search (banana recall)" "$OUT"
expect "eval reports 4D" "4D lead (fused, grouped, engram first)" "$OUT"
expect "eval prints hit@1 and hit@5" "hit@1  hit@5" "$OUT"
expect "eval counts the questions the memory cannot answer" "2 do not" "$OUT"

echo "--- a note written after the mint is placed with vista assign"
run remember "A storm lifted a corner of the new roof felt on the shed, and it was nailed back down." --when 2026-11-20 --title "Shed roof after the storm" --kind event --topic shed
run vista status
expect "vista status sees a note without a blob" "1 note written since have no blob yet" "$OUT"
run vista assign; echo "$OUT"
expect "vista assign places it" "assign: 1 note placed" "$OUT"

echo "--- no outside embedder, even with a key in the environment"
OUT="$("$PY" "$HERE/no_outside_embedder.py" "Which shed did I go for in the end?" 2>&1)"; echo "$OUT"
expect "every connection went to this computer" "every lookup and connection went to this computer: 127.0.0.1" "$OUT"
expect "the engine's Voyage module was never imported" "ok    the engine's Voyage module was never imported" "$OUT"
expect "proved" "no outside embedder: PROVED" "$OUT"

echo "--- 4. the feeder: BANANA_FEEDER=4d feeds from 4D recall on message 3"
: > "$T"
OUT1="$(BANANA_FEEDER=4d hook prompt '"prompt": "Morning. A few questions about the allotment today."')"
row user "Morning. A few questions about the allotment today."; row assistant "Good morning. Go on."
OUT2="$(BANANA_FEEDER=4d hook prompt '"prompt": "Mostly about the building on it."')"
row user "Mostly about the building on it."; row assistant "Right."
row user "Which shed did I go for in the end, and what did it cost?"
OUT3="$(BANANA_FEEDER=4d hook prompt '"prompt": "Which shed did I go for in the end, and what did it cost?"')"; echo "$OUT3"
[ -z "$OUT1" ] && ok "message 1: nothing injected" || no "message 1: nothing injected"
[ -z "$OUT2" ] && ok "message 2: nothing injected" || no "message 2: nothing injected"
expect "message 3: fed from 4D recall" "GROUNDING (message 3, from 4D recall" "$OUT3"
expect "the feeder leads with the working answer" "[engram, settled 21 Mar 2026] The shed is up" "$OUT3"
row assistant "Wilf's second-hand shed, 60 pounds."; row user "And the base?"; row assistant "Slabs on sand."; row user "Thanks."; row assistant "Any time."
row user "What was the total budget for the shed?"
OUT6="$(hook prompt '"prompt": "What was the total budget for the shed?"')"; echo "$OUT6"
expect "the default feeder is still plain meaning search" "GROUNDING (message 6, from your own notes" "$OUT6"
refuse "and plain does not claim to be 4D" "4D recall" "$OUT6"
tail -3 "$BANANA_RUNTIME/logs/hooks.jsonl"
refuse "the 4d feeder did not fall back" "4d-feeder-fell-back" "$(tail -8 "$BANANA_RUNTIME/logs/hooks.jsonl")"

echo "--- 5. doctor knows the 4D layer"
OUT="$(BANANA_FEEDER=4d "$B" doctor 2>&1)"; echo "$OUT" | grep -E "4D|Feeder|All good|problem"
expect "doctor: the feeder is 4d" "4d: every third message is grounded by 4D recall" "$OUT"
expect "doctor: the lattice is present" "lattice present:" "$OUT"
expect "doctor: the engrams are counted" "1 working answer (2 engram versions in all, agent label 'composed-engram')" "$OUT"
expect "doctor is all green" "All good." "$OUT"
OUT="$("$B" cypher "MATCH (n) DETACH DELETE n" 2>&1)"
expect "the memory is still append-only" "Refused" "$OUT"

echo
echo "Stage 3: $PASS passed, $FAIL failed"
[ "$FAIL" = "0" ]
