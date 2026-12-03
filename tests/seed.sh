#!/bin/bash
# Seed test: the optional foundation seed, and docs/FOUNDATION.md.
#
# Banana starts empty. This test proves that it still does unless a seed is asked for; that the
# seeded notes are ordinary notes (through the gate, both times, the seed as the writer); that
# the right question finds the right principle; that seeded notes stay out of the way of
# ordinary ones; that seeding twice adds nothing; that a seeded note can be corrected; and that
# every file, test step and command named in docs/FOUNDATION.md exists.
#
# Run it only against a fresh, EMPTY throwaway runtime (with or without the 4D layer):
#   BANANA_RUNTIME=/path/to/empty-test-runtime ./install.sh
#   BANANA_RUNTIME=/path/to/empty-test-runtime tests/seed.sh /path/to/empty/work/folder
set -u
[ -n "${BANANA_RUNTIME:-}" ] || { echo "Set BANANA_RUNTIME to a throwaway runtime folder first."; exit 1; }
WORK="${1:?give a work folder for the test files}"
HERE="$(cd -P "$(dirname "$0")" && pwd)"
REPO="$(cd -P "$HERE/.." && pwd)"
B="$REPO/bin/banana"
PY="$BANANA_RUNTIME/venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1
export BANANA_VOICE=off           # nothing is spoken
mkdir -p "$WORK"
STAMP="$(date +%H%M%S)"
PLAIN="$WORK/plain-home-$STAMP"
SEEDED="$WORK/seeded-home-$STAMP"
SID="test-seed-$STAMP"
T="$WORK/transcript-seed-$STAMP.jsonl"
SEED_NOTES="$REPO/templates/seeds/foundation/notes.jsonl"
PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); echo "PASS  $1"; }
no() { FAIL=$((FAIL + 1)); echo "FAIL  $1"; }
expect() { if printf '%s' "$3" | grep -qF -- "$2"; then ok "$1"; else no "$1 (wanted: $2)"; printf '%s\n' "$3" | sed 's/^/      /'; fi; }
refuse() { if printf '%s' "$3" | grep -qF -- "$2"; then no "$1 (found: $2)"; else ok "$1"; fi; }
run() { OUT="$("$B" "$@" 2>&1)"; RC=$?; }
count() { "$B" cypher "$1" 2>&1 | head -1; }
first() { printf '%s\n' "$1" | sed -n '2p'; }      # the first hit of a recall: line 2, under the header
note_id() { printf '%s' "$1" | sed -n 's/.* id \(note:[^ ]*\).*/\1/p' | head -1; }
row() { "$PY" "$HERE/fake_transcript.py" "$T" "$@"; }
hook() {  # hook NAME 'extra json fields'
  printf '{"session_id": "%s", "transcript_path": "%s", "cwd": "%s", "hook_event_name": "x"%s}' "$SID" "$T" "$PLAIN" "${2:+, $2}" | "$B" hook "$1"
}

N="$(count "MATCH (n) WHERE n:Passage OR n:Engram OR n:Session RETURN count(n) AS n")"
[ "$N" = '{"n": 0}' ] || { echo "This runtime is not empty ($N). The seed test needs a fresh one."; exit 1; }
WANT="$(grep -c . "$SEED_NOTES")"

echo "--- 1. without the flag: init seeds nothing"
run --version; echo "$OUT"
expect "the version is 0.5.0" "banana 0.5.0" "$OUT"
OUT="$("$B" init "$PLAIN" --name Pip --user "A keen gardener who also mends bikes." --purpose "Keep track of the garden, the bike and the reading list." 2>&1)"; echo "$OUT" | tail -5
refuse "init without --seed says nothing about a seed" "seed foundation" "$OUT"
refuse "no 'How you think' section in CLAUDE.md" "How you think" "$(cat "$PLAIN/CLAUDE.md")"
OUT="$(count "MATCH (p:Passage) RETURN count(p) AS notes, sum(CASE WHEN p.kind = 'foundation' THEN 1 ELSE 0 END) AS foundation, sum(CASE WHEN p.kind = 'identity' THEN 1 ELSE 0 END) AS identity")"; echo "$OUT"
expect "the memory holds the three identity notes and nothing else" '"notes": 3, "foundation": 0, "identity": 3' "$OUT"
refuse "the wake text does not mention a foundation" "foundation" "$("$B" wake 2>&1)"
run seed; echo "$OUT"
expect "banana seed with no name lists the seeds and writes nothing" "foundation: $WANT notes" "$OUT"
expect "listing wrote nothing" '"foundation": 0' "$(count "MATCH (p:Passage) RETURN sum(CASE WHEN p.kind = 'foundation' THEN 1 ELSE 0 END) AS foundation")"
run seed no-such-seed; echo "$OUT"
expect "an unknown seed is refused in plain words" "There is no seed called 'no-such-seed'" "$OUT"
[ "$RC" != "0" ] && ok "and exits with an error" || no "and exits with an error"

echo "--- 2. the seed: ordinary notes, with both times and the seed as the writer"
run seed foundation; echo "$OUT"
SEED_OUT="$OUT"
expect "the seed says what it added" "seed foundation: $WANT added, 0 already there" "$OUT"
[ "$(printf '%s\n' "$OUT" | grep -c '^  added: ')" = "$WANT" ] && ok "it lists every note it added" || no "it lists every note it added"
OUT="$(count "MATCH (p:Passage {kind: 'foundation'}) RETURN count(p) AS notes, sum(CASE WHEN p.agent = 'seed:foundation' THEN 1 ELSE 0 END) AS by_the_seed, sum(CASE WHEN p.origin = 'graph' AND p.status = 'current' THEN 1 ELSE 0 END) AS graph_born, sum(CASE WHEN p.embedding IS NOT NULL THEN 1 ELSE 0 END) AS embedded")"; echo "$OUT"
expect "every seeded note has kind foundation, the seed as its writer, and an embedding" "\"notes\": $WANT, \"by_the_seed\": $WANT, \"graph_born\": $WANT, \"embedded\": $WANT" "$OUT"
OUT="$(count "MATCH (p:Passage {kind: 'foundation'}) RETURN sum(CASE WHEN p.ts STARTS WITH '2026-05-01' AND p.ts_precision = 'month' AND p.happened_kind = 'stated' AND p.happened_start STARTS WITH '2026-05-01' AND p.happened_end STARTS WITH '2026-06-01' THEN 1 ELSE 0 END) AS happened_may_2026, sum(CASE WHEN p.written_at IS NOT NULL AND p.written_by >= '2026-06' AND p.written_by > p.happened_end THEN 1 ELSE 0 END) AS written_later")"; echo "$OUT"
expect "both times: each happened in May 2026 (to the month) and was written now" "\"happened_may_2026\": $WANT, \"written_later\": $WANT" "$OUT"
OUT="$(count "MATCH (p:Passage {kind: 'foundation'}) WHERE p.source_file STARTS WITH 'seed/foundation/' RETURN count(DISTINCT p.source_file) AS chains")"
expect "each has a chain of its own under seed/foundation/" "\"chains\": $WANT" "$OUT"
OUT="$(count "MATCH (p:Passage {kind: 'foundation'})-[:ABOUT]->(t:Topic {name: 'foundation'}) RETURN count(p) AS on_topic")"
expect "each is about the topic foundation" "\"on_topic\": $WANT" "$OUT"
OUT="$(count "MATCH (p:Passage) WHERE p.kind <> 'foundation' AND p.agent STARTS WITH 'seed:' RETURN count(p) AS n")"
expect "the identity notes are still the assistant's own" '"n": 0' "$OUT"
run times --show "$(note_id "$SEED_OUT")"; echo "$OUT" | head -6
expect "banana times shows a seeded note's two times" "2026-05" "$OUT"
OUT="$("$B" cypher "MATCH (p:Passage {kind: 'foundation'}) DETACH DELETE p" 2>&1)"
expect "a seeded note is behind the same gate: a delete is refused" "Refused" "$OUT"

echo "--- 3. recall finds the right principle first"
ask() {  # ask "question" "title that must come first"
  run recall "$1" -k 3; echo "$OUT" | grep '^\['
  expect "\"$1\" -> $2" "$2" "$(first "$OUT")"
}
ask "why can I never delete a note" "Why I can never delete or edit a note"
ask "does it matter which model I use" "I am a pattern, and the model underneath can be replaced"
ask "why should notes be short" "Keep notes short: write the resolution, not the discussion"
ask "why does every note have two dates" "Every note has two times"
ask "what wins when a rule and the task in front of me conflict" "When intentions conflict"
ask "what should I do when I am corrected" "A correction is a gift"
ask "can I change the foundation notes I was given" "My foundation notes are a starting point I may outgrow"
run recall --recent 20 --kind foundation
[ "$(printf '%s\n' "$OUT" | grep -c '(foundation)')" = "$WANT" ] && ok "recall --recent --kind foundation lists them all" || no "recall --recent --kind foundation lists them all"
HAS_4D=no; "$B" doctor 2>&1 | grep -q "the recall engine imports" && HAS_4D=yes
if [ "$HAS_4D" = "yes" ]; then
  run 4d ask "why can I never delete a note" --limit 3; echo "$OUT" | head -4
  expect "4d ask answers with the principle too, when asked" "Why I can never delete or edit a note   [foundation]" "$(printf '%s\n' "$OUT" | sed -n '3p')"
  run 4d slice "May 2026"
  expect "4d slice shows the seed where it happened, in May 2026" "Why I can never delete or edit a note" "$OUT"
else
  echo "NOTE  this runtime has no 4D layer, so the two 4D checks were skipped. Not counted."
fi

echo "--- 4. ordinary recall still works, and the seed stays out of what arrives unasked"
N1="$("$B" remember "Tomatoes go out in the garden after the last frost, around the middle of May." --when 2026-03-01 --title "Tomato planting" --kind fact --topic garden 2>&1)"; echo "$N1"
N2="$("$B" remember "The bike's bottom bracket was creaking. Cleaned and regreased it, and replaced the left crank bolt." --when "2026-03-14 10:30" --title "Bike bottom bracket repair" --kind event --topic bike 2>&1)"; echo "$N2"
N3="$("$B" remember "Reading list for spring: The Overstory, then A Field Guide to Getting Lost." --when 2026-03 --title "Spring reading list" --kind decision --topic reading 2>&1)"; echo "$N3"
run recall "when should I plant the tomatoes outside"; echo "$OUT" | grep '^\['
expect "a question about tomatoes returns the tomato note first" "Tomato planting" "$(first "$OUT")"
refuse "and no seeded principle trails behind it" "(foundation" "$OUT"
run recall "tomatoes" --words
refuse "nor in a search by words" "(foundation" "$OUT"
if [ "$HAS_4D" = "yes" ]; then
  run 4d ask "when should I plant the tomatoes outside"; echo "$OUT" | grep '^[0-9]'
  expect "4d ask about tomatoes leads with the tomato note" "Tomato planting" "$(printf '%s\n' "$OUT" | sed -n '3p')"
  refuse "and brings no seeded principle with it" "[foundation]" "$OUT"
  run 4d ask "when should I plant the tomatoes outside" --layer foundation
  expect "4d ask --layer foundation still shows them when asked by name" "[foundation]" "$OUT"
fi
run recall "what was wrong with the bicycle" -k 1
expect "and the bike question finds the bike note" "Bike bottom bracket repair" "$OUT"
run recall "which books am I going to read" -k 1
expect "and the reading list" "Spring reading list" "$OUT"
run recall "why can I never delete a note" -k 1
expect "the principle is still first for its own question" "Why I can never delete or edit a note" "$OUT"
run wake; echo "$OUT"
expect "the wake text lists the ordinary notes as recent" "Tomato planting" "$OUT"
refuse "the wake text does not list a seeded note among them" "Why I can never delete" "$OUT"
expect "it says in one line that the foundation is there" "You also carry $WANT foundation notes" "$OUT"
# The feeder (every third message). A message about notes themselves sits close to the seeded
# principles in meaning, so this is the hard case: nothing seeded may be fed unasked.
: > "$T"
hook prompt '"prompt": "Morning."' >/dev/null; row user "Morning."; row assistant "Good morning."
hook prompt '"prompt": "A question about notes."' >/dev/null; row user "A question about notes."; row assistant "Go on."
row user "Why can I never delete a note, and why should notes be short?"
OUT="$(hook prompt '"prompt": "Why can I never delete a note, and why should notes be short?"')"; echo "$OUT"
refuse "the feeder does not feed a seeded principle" "Why I can never delete" "$OUT"
refuse "nor any other seeded note" "Keep notes short" "$OUT"
row assistant "Because the record only grows."; row user "x"; row assistant "y"; row user "z"; row assistant "w"
row user "When is it safe to put the tomato plants outside?"
OUT="$(hook prompt '"prompt": "When is it safe to put the tomato plants outside?"')"; echo "$OUT"
expect "the feeder still feeds an ordinary note" "Tomato planting" "$OUT"
refuse "with no seeded note beside it" "[2026-05]" "$OUT"

echo "--- 5. seeding again adds nothing"
run seed foundation; echo "$OUT"
expect "the second run adds nothing" "seed foundation: 0 added, $WANT already there" "$OUT"
OUT="$(count "MATCH (p:Passage {kind: 'foundation'}) RETURN count(p) AS notes")"
expect "the count has not moved" "\"notes\": $WANT" "$OUT"

echo "--- 6. a seeded note can be outgrown: superseded, with the old one kept"
OLD_ID="$("$B" cypher "MATCH (p:Passage {source_file: 'seed/foundation/write-the-resolution'}) RETURN p.id AS id" | sed -n 's/.*"id": "\([^"]*\)".*/\1/p' | head -1)"; echo "$OLD_ID"
run supersede "$OLD_ID" "Keep a note short and to one thing, but add the one reason behind it when the reason is what will be forgotten." --when now --reason "learned from use: a bare resolution lost its why"; echo "$OUT"
expect "the supersede is accepted" "version 2 is now current" "$OUT"
OUT="$(count "MATCH (n:Passage)-[s:SUPERSEDES]->(o:Passage {id: '$OLD_ID'}) RETURN n.kind AS kind, n.agent AS new_writer, o.agent AS old_writer, o.status AS old_status, n.source_file = o.source_file AS same_chain")"; echo "$OUT"
expect "the new version is the assistant's own, the old one is the seed's and is kept" '"kind": "foundation", "new_writer": "Banana", "old_writer": "seed:foundation", "old_status": "superseded", "same_chain": true' "$OUT"
run recall "why should notes be short" -k 1 --history; echo "$OUT"
expect "recall now leads with the assistant's version" "add the one reason behind it" "$(printf '%s\n' "$OUT" | sed -n '2,3p')"
expect "and --history shows the seeded words" "earlier, version 1" "$OUT"
expect "the old words are still there to read" "A long transcript does not." "$OUT"
run seed foundation; echo "$OUT" | head -1
expect "seeding again does not put the old words back" "seed foundation: 0 added, $WANT already there" "$OUT"
OUT="$(count "MATCH (p:Passage {kind: 'foundation'}) RETURN count(p) AS notes, sum(CASE WHEN p.status = 'current' THEN 1 ELSE 0 END) AS current")"
expect "one more note in all, the same number current" "\"notes\": $((WANT + 1)), \"current\": $WANT" "$OUT"

echo "--- 7. with the flag: init puts the section in CLAUDE.md and runs the seed"
OUT="$("$B" init "$SEEDED" --name Fern --user "A keen walker." --purpose "Keep track of walks." --seed foundation 2>&1)"; echo "$OUT" | tail -6
expect "init says the section was added" "CLAUDE.md added" "$OUT"
expect "init ran the seed (nothing new here: this memory has it already)" "seed foundation: 0 added, $WANT already there" "$OUT"
MD="$(cat "$SEEDED/CLAUDE.md")"
expect "CLAUDE.md has the section" "## How you think" "$MD"
expect "the section carries the standpoint" "running on a replaceable model" "$MD"
expect "and the order of intentions" "Identity, then rules, then feedback, then context" "$MD"
expect "and that the seed may be outgrown" "outgrow any of them by superseding" "$MD"
expect "the ordinary rules are still there above it" "## Rules" "$MD"
refuse "no placeholder left behind" "{{" "$MD"
[ "$(printf '%s\n' "$MD" | grep -c '^## How you think')" = "1" ] && ok "the section is there once" || no "the section is there once"
"$B" init "$SEEDED" --name Fern --user "A keen walker." --purpose "Keep track of walks." --seed foundation >/dev/null 2>&1
[ "$(grep -c '^## How you think' "$SEEDED/CLAUDE.md")" = "1" ] && ok "running init --seed again does not add it twice" || no "running init --seed again does not add it twice"
[ "$(find "$SEEDED" -name '*.md' | grep -c .)" = "4" ] && ok "no new .md file: only CLAUDE.md and the three skills" || no "no new .md file"
OUT="$("$B" init "$WORK/never-$STAMP" --name X --user x --purpose x --seed no-such-seed 2>&1)"
expect "init with an unknown seed is refused" "There is no seed called" "$OUT"
[ ! -e "$WORK/never-$STAMP" ] && ok "and it wrote nothing" || no "and it wrote nothing"
[ ! -e "$REPO/templates/seeds/foundation/CLAUDE.md" ] && [ -z "$(find "$REPO" -name CLAUDE.md -not -path '*/.git/*')" ] && ok "no file called CLAUDE.md anywhere in the repo" || no "no file called CLAUDE.md anywhere in the repo"

echo "--- 8. the doc stays true: every file, test step and command it names exists"
OUT="$("$PY" "$HERE/check_doc.py" "$REPO" 2>&1)"; echo "$OUT"
expect "every path, test step, command and function named in the doc exists" "nothing missing" "$OUT"
refuse "the checker found paths to check" "doc: 0 paths" "$OUT"
refuse "and test steps" " 0 test steps" "$OUT"
refuse "and commands" " 0 commands" "$OUT"
expect "the doc is short enough to read in about ten minutes" "readable=yes" "$OUT"
refuse "the doc marks what is not built" "not_yet=0" "$OUT"

echo "--- 9. no model calls: nothing in the package talks to a language model"
OUT="$(cd "$REPO" && grep -nE "^[[:space:]]*(import|from)[[:space:]]+(anthropic|openai|ollama|litellm|langchain|google\.generativeai|mistralai|cohere|transformers|torch)" banana/*.py; grep -nE "api/generate|api/chat|/v1/messages|chat/completions|/v1/responses" banana/*.py; true)"
[ -z "$OUT" ] && ok "no model library is imported and no text-generating address is named" || { no "no model library or text-generating address"; echo "$OUT"; }
OUT="$(cd "$REPO" && grep -lE "urllib|http\.client|requests|httpx|aiohttp" banana/*.py | tr '\n' ' ')"; echo "files that can open a web connection: $OUT"
[ "$OUT" = "banana/embed.py " ] && ok "only the embedder opens a web connection" || no "only the embedder opens a web connection"
OUT="$(cd "$REPO" && grep -oE '"/api/[a-z]+"' banana/embed.py | sort -u | tr '\n' ' ')"; echo "addresses the embedder calls: $OUT"
[ "$OUT" = '"/api/embed" "/api/embeddings" "/api/tags" ' ] && ok "and it asks only for embeddings and the list of models" || no "and it asks only for embeddings and the list of models"
expect "the embedder's address is this computer by default" '"BANANA_OLLAMA_URL": "http://127.0.0.1:11434"' "$(cat "$REPO/banana/config.py")"

echo "--- 10. the scans: plain ASCII, nothing personal, no private paths or addresses, no secrets"
OUT="$("$PY" "$HERE/scan_repo.py" "$REPO" 2>&1)"; echo "$OUT"
refuse "the scan read the repo's files" "scanned 0 files" "$OUT"
expect "plain ASCII everywhere (but the middle dot already in banana/recall4d.py)" "non-ascii: 0" "$OUT"
expect "no em dash or en dash" "em dash: 0" "$OUT"
expect "no personal or project names" "names: 0" "$OUT"
expect "no private paths" "paths: 0" "$OUT"
expect "no home, tailnet or mail addresses" "addresses: 0" "$OUT"
expect "nothing about health" "health: 0" "$OUT"
expect "no secrets" "secrets: 0" "$OUT"
expect "the one credit to the source is in the doc, and only there" "credit: docs/FOUNDATION.md" "$(printf '%s\n' "$OUT" | grep '^credit: ')"
[ "$(printf '%s\n' "$OUT" | grep -c '^credit: docs/FOUNDATION.md$')" = "1" ] && ok "and nowhere else" || no "and nowhere else"
run doctor; echo "$OUT" | grep -E "All good|problem"
expect "doctor is all green at the end" "All good." "$OUT"
OUT="$("$B" cypher "MATCH (n) DETACH DELETE n" 2>&1)"
expect "and the memory is still append-only" "Refused" "$OUT"

echo
echo "Seed: $PASS passed, $FAIL failed"
[ "$FAIL" = "0" ]
