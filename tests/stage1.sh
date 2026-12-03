#!/bin/bash
# Stage 1 test: the core, with made-up notes. Run it only against a throwaway runtime, because
# it writes test notes into the memory:
#   BANANA_RUNTIME=/path/to/test-runtime tests/stage1.sh
set -u
[ -n "${BANANA_RUNTIME:-}" ] || { echo "Set BANANA_RUNTIME to a throwaway runtime folder first."; exit 1; }
B="$(cd -P "$(dirname "$0")/.." && pwd)/bin/banana"
PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); echo "PASS  $1"; }
no() { FAIL=$((FAIL + 1)); echo "FAIL  $1"; }
expect() {  # expect "name" "text that must appear" "output"
  if printf '%s' "$3" | grep -qF -- "$2"; then ok "$1"; else no "$1 (wanted: $2)"; printf '%s\n' "$3" | sed 's/^/      /'; fi
}
refuse() {  # refuse "name" "text that must not appear" "output"
  if printf '%s' "$3" | grep -qF -- "$2"; then no "$1 (found: $2)"; else ok "$1"; fi
}

echo "--- 1. doctor"
OUT="$("$B" doctor 2>&1)"; echo "$OUT" | tail -3
expect "doctor is all green" "All good." "$OUT"

echo "--- 2. three notes"
N1="$("$B" remember "Tomatoes go out in the garden after the last frost, around the middle of April." --when 2026-03-01 --title "Tomato planting" --kind fact --topic garden 2>&1)"; echo "$N1"
N2="$("$B" remember "The bike's bottom bracket was creaking. Cleaned and regreased it, and replaced the left crank bolt." --when "2026-03-14 10:30" --title "Bike bottom bracket repair" --kind event --topic bike 2>&1)"; echo "$N2"
N3="$("$B" remember "Reading list for spring: The Overstory, then A Field Guide to Getting Lost." --when 2026-03 --title "Spring reading list" --kind decision --topic reading 2>&1)"; echo "$N3"
expect "note 1 written" "remembered: Tomato planting" "$N1"
expect "note 2 written" "remembered: Bike bottom bracket repair" "$N2"
expect "note 3 written" "remembered: Spring reading list" "$N3"
ID1="$(printf '%s' "$N1" | sed -n 's/.* id \(note:[^ ]*\).*/\1/p')"

echo "--- 3. a note without a time is refused"
OUT="$("$B" remember "The shed needs a new roof." 2>&1)"; echo "$OUT" | tail -1
expect "no --when, no note" "--when" "$OUT"

echo "--- 4. supersede the first note"
OUT="$("$B" supersede "$ID1" "Tomatoes go out in the garden after the last frost, around the middle of May, not April." --when now --reason "April was too early; the frost came back" 2>&1)"; echo "$OUT"
expect "supersede accepted" "version 2 is now current" "$OUT"

echo "--- 5. recall by meaning returns the new one"
OUT="$("$B" recall "when should I plant the tomatoes outside" 2>&1)"; echo "$OUT"
FIRST="$(printf '%s\n' "$OUT" | sed -n '2,3p')"
expect "first hit is the tomato note" "Tomato planting" "$FIRST"
expect "first hit is the new version" "middle of May" "$FIRST"
refuse "the old version is not shown" "middle of April." "$OUT"
OUT="$("$B" recall "what was wrong with the bicycle" -k 1 2>&1)"
expect "a different question finds a different note" "Bike bottom bracket repair" "$OUT"
OUT="$("$B" recall "which books am I going to read" -k 1 2>&1)"
expect "and the reading list" "Spring reading list" "$OUT"

echo "--- 6. --history shows the old one"
OUT="$("$B" recall "when should I plant the tomatoes outside" -k 1 --history 2>&1)"; echo "$OUT"
expect "history shows version 1" "earlier, version 1" "$OUT"
expect "history shows the old text" "middle of April." "$OUT"

echo "--- 7. a delete typed through the client is refused"
OUT="$("$B" cypher "MATCH (n) DETACH DELETE n" 2>&1)"; echo "$OUT"
expect "DETACH DELETE refused" "Refused" "$OUT"
OUT="$("$B" cypher "MATCH (p:Passage) REMOVE p.text" 2>&1)"
expect "REMOVE refused" "Refused" "$OUT"
OUT="$("$B" cypher "MATCH (p:Passage) SET p.text = 'x'" 2>&1)"
expect "a write through the read-only command refused" "Refused" "$OUT"
OUT="$("$B" cypher "MATCH (p:Passage) RETURN count(p) AS notes, sum(CASE WHEN p.status = 'current' THEN 1 ELSE 0 END) AS current" 2>&1)"; echo "$OUT"
expect "all four notes are still there, three current" '"notes": 4, "current": 3' "$OUT"

echo "--- 8. the SUPERSEDES link points from new to old"
OUT="$("$B" cypher "MATCH (n:Passage)-[:SUPERSEDES]->(o:Passage) RETURN n.version AS new, n.status AS new_status, o.version AS old, o.status AS old_status, n.source_file = o.source_file AS same_chain" 2>&1)"; echo "$OUT"
expect "new to old" '"new": 2, "new_status": "current", "old": 1, "old_status": "superseded", "same_chain": true' "$OUT"

echo "--- 9. wake"
OUT="$("$B" wake 2>&1)"; echo "$OUT"
expect "wake gives the date" "Now: " "$OUT"
expect "wake shows a recent note" "Spring reading list" "$OUT"

echo "--- 10. a secret typed into a note is cut out"
FAKEKEY="sk-ant-api03-$(printf 'Q%.0s' $(seq 1 40))"   # made up, built here so no key sits in this file
OUT="$("$B" remember "The test service key is $FAKEKEY and it lives in the vault." --when now --title "Test service key" --kind fact 2>&1)"; echo "$OUT"
expect "the note is still written" "remembered: Test service key" "$OUT"
expect "it says what was cut" "cut out of this note" "$OUT"
OUT="$("$B" cypher "MATCH (p:Passage {title: 'Test service key'}) RETURN p.text AS text, p.scrubbed AS scrubbed" 2>&1)"; echo "$OUT"
refuse "the key is not stored" "QQQQQQQQQQ" "$OUT"
expect "the note keeps a count of the cut" '"scrubbed": 1' "$OUT"

echo
echo "Stage 1: $PASS passed, $FAIL failed"
[ "$FAIL" = "0" ]
