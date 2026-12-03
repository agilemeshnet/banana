#!/bin/bash
# Stage 2 test: the hooks, driven the way Claude Code drives them: each hook is handed its JSON
# on standard input, with a made-up transcript file. Nothing is spoken aloud: the voice is
# rendered to a file. Run it only against a throwaway runtime, after tests/stage1.sh:
#   BANANA_RUNTIME=/path/to/test-runtime tests/stage2.sh /path/to/empty/work/folder
set -u
[ -n "${BANANA_RUNTIME:-}" ] || { echo "Set BANANA_RUNTIME to a throwaway runtime folder first."; exit 1; }
WORK="${1:?give a work folder for the test files}"
HERE="$(cd -P "$(dirname "$0")" && pwd)"
B="$HERE/../bin/banana"
PY="$BANANA_RUNTIME/venv/bin/python"
mkdir -p "$WORK"
STAMP="$(date +%H%M%S)"
SID="test-session-$STAMP"
T="$WORK/transcript-$STAMP.jsonl"
HOME_DIR="$WORK/pip-home-$STAMP"
export BANANA_VOICE_OUT="$WORK/voice-$STAMP.aiff"     # never the speakers
FAKE_KEY="sk-ant-api03-FAKEFAKEFAKEFAKEFAKEFAKE1234567890"
PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); echo "PASS  $1"; }
no() { FAIL=$((FAIL + 1)); echo "FAIL  $1"; }
expect() { if printf '%s' "$3" | grep -qF -- "$2"; then ok "$1"; else no "$1 (wanted: $2)"; printf '%s\n' "$3" | sed 's/^/      /'; fi; }
refuse() { if printf '%s' "$3" | grep -qF -- "$2"; then no "$1 (found: $2)"; else ok "$1"; fi; }
row() { "$PY" "$HERE/fake_transcript.py" "$T" "$@"; }
hook() {  # hook NAME 'extra json fields'
  printf '{"session_id": "%s", "transcript_path": "%s", "cwd": "%s", "hook_event_name": "x"%s}' "$SID" "$T" "$HOME_DIR" "${2:+, $2}" | "$B" hook "$1"
}

echo "--- 1. banana init on a test folder"
OUT="$("$B" init "$HOME_DIR" --name Pip --user "A keen gardener who also mends bikes." --purpose "Keep track of the garden, the bike and the reading list." 2>&1)"; echo "$OUT"
expect "init wrote the rule file" "CLAUDE.md" "$OUT"
expect "the rule file carries the name" "You are Pip" "$(cat "$HOME_DIR/CLAUDE.md")"
S="$(cat "$HOME_DIR/.claude/settings.json")"
expect "Claude Code's file memory is off" '"autoMemoryEnabled": false' "$S"
for h in session-start prompt pre-compact stop session-end; do expect "settings has the $h hook" "hook $h" "$S"; done
refuse "no placeholder left behind" "{{" "$S$(cat "$HOME_DIR/CLAUDE.md")"
"$PY" -c "import json,sys; json.load(open(sys.argv[1]))" "$HOME_DIR/.claude/settings.json" && ok "settings.json is valid JSON" || no "settings.json is valid JSON"

echo "--- 2. SessionStart: a new session knows its name without being told"
: > "$T"
OUT="$(hook session-start '"source": "startup"')"; echo "$OUT"
expect "wake names the assistant" "You are Pip" "$OUT"
expect "wake gives today's date" "Now: $(date +%A)" "$OUT"
expect "wake says who it works with" "A keen gardener" "$OUT"
expect "wake shows notes from Stage 1" "Tomato planting" "$OUT"

echo "--- 3. the feeder: quiet on messages 1 and 2, grounding on message 3"
OUT1="$(hook prompt '"prompt": "Morning. Can you help me plan the weekend?"')"
row user "Morning. Can you help me plan the weekend?"; row assistant "Good morning. Happily: what is on the list?"
OUT2="$(hook prompt '"prompt": "Mostly jobs outdoors, and one on the bike."')"
row user "Mostly jobs outdoors, and one on the bike."; row assistant "Right. Tell me the first job."
row user "When is it safe to put the tomato plants outside?"     # Claude Code writes the row, then calls the hook
OUT3="$(hook prompt '"prompt": "When is it safe to put the tomato plants outside?"')"; echo "$OUT3"
[ -z "$OUT1" ] && ok "message 1: nothing injected" || no "message 1: nothing injected"
[ -z "$OUT2" ] && ok "message 2: nothing injected" || no "message 2: nothing injected"
expect "message 3: grounding injected" "GROUNDING (message 3" "$OUT3"
expect "the grounding is the right note, current version" "middle of May" "$OUT3"
refuse "the superseded version is not fed" "middle of April." "$OUT3"
row assistant "After the last frost: your note says the middle of May. The old April date was replaced."
OUT="$(BANANA_FEEDER=off hook prompt '"prompt": "x"'; row user "And the bike?"; row assistant "The bottom bracket was done in March."; row user "Good."; row assistant "Yes."; BANANA_FEEDER=off hook prompt '"prompt": "What about the tomato plants again?"')"
[ -z "$OUT" ] && ok "BANANA_FEEDER=off: nothing injected on message 6" || no "BANANA_FEEDER=off: nothing injected on message 6"
row user "What about the tomato plants again?"; row assistant "Middle of May."

echo "--- 4. Stop: the voice (rendered to a file, not played) and the conversation record"
row user "Here is the key for the seed catalogue site: $FAKE_KEY and also CATALOGUE_PASSWORD=hunter2hunter2 thanks"
REPLY="**Done.** I will not keep that key. Here is more detail that should not be spoken."
row assistant "$REPLY"
rm -f "$BANANA_VOICE_OUT"
hook stop "\"last_assistant_message\": \"$REPLY\""; RC=$?
sleep 3
[ "$RC" = "0" ] && ok "stop hook exits 0" || no "stop hook exits 0"
[ -s "$BANANA_VOICE_OUT" ] && ok "the voice rendered a sound file ($(wc -c < "$BANANA_VOICE_OUT" | tr -d ' ') bytes)" || no "the voice rendered a sound file"
OUT="$("$PY" -c "import sys; sys.path.insert(0, sys.argv[1]); from banana import voice; print(voice.first_sentence(sys.argv[2])); print(' '.join(voice.command('x y')[:1]))" "$HERE/.." "$REPLY")"; echo "$OUT"
expect "only the first sentence is spoken, without the markdown" "Done." "$(printf '%s' "$OUT" | head -1)"
refuse "the rest is not spoken" "detail" "$(printf '%s' "$OUT" | head -1)"
OUT="$("$B" cypher "MATCH (s:Session {session_id: '$SID'})-[:CONTAINS_TURN]->(t:ConversationTurn) RETURN count(t) AS turns, sum(CASE WHEN t.role = 'user' THEN 1 ELSE 0 END) AS from_user, sum(t.secrets_removed) AS secrets_removed")"; echo "$OUT"
expect "every turn is in the graph" '"turns": 14, "from_user": 7' "$OUT"
OUT="$("$B" cypher "MATCH (t:ConversationTurn) WHERE t.content CONTAINS 'FAKEFAKE' OR t.content CONTAINS 'hunter2' RETURN count(t) AS leaked")"; echo "$OUT"
expect "the planted fake key is not in the graph" '"leaked": 0' "$OUT"
OUT="$("$B" cypher "MATCH (t:ConversationTurn {session_id: '$SID'}) WHERE t.content CONTAINS 'seed catalogue' RETURN t.content AS content")"; echo "$OUT"
expect "the turn itself is kept, with the secrets cut out" "[secret removed]" "$OUT"
hook stop "\"last_assistant_message\": \"$REPLY\""; sleep 1
OUT="$("$B" cypher "MATCH (s:Session {session_id: '$SID'})-[:CONTAINS_TURN]->(t:ConversationTurn) RETURN count(t) AS turns")"
expect "running the hook twice adds nothing twice" '"turns": 14' "$OUT"
OUT="$("$B" cypher "MATCH (:ConversationTurn {session_id: '$SID'})-[f:FOLLOWED_BY]->(:ConversationTurn) RETURN count(f) AS links")"
expect "the turns are linked in order" '"links": 13' "$OUT"
rm -f "$BANANA_VOICE_OUT"
BANANA_VOICE=off hook stop "\"last_assistant_message\": \"$REPLY\""; sleep 2
[ ! -e "$BANANA_VOICE_OUT" ] && ok "BANANA_VOICE=off: nothing is spoken" || no "BANANA_VOICE=off: nothing is spoken"
BEFORE="$("$B" cypher "MATCH (t:ConversationTurn) RETURN count(t) AS n" | head -1)"
row user "This one is off the record."; row assistant "Understood, nothing kept."
BANANA_RECORD=off hook stop '"last_assistant_message": "Understood, nothing kept."'; sleep 1
AFTER="$("$B" cypher "MATCH (t:ConversationTurn) RETURN count(t) AS n" | head -1)"
[ "$BEFORE" = "$AFTER" ] && ok "BANANA_RECORD=off: nothing is recorded" || no "BANANA_RECORD=off: nothing is recorded ($BEFORE then $AFTER)"

echo "--- 5. PreCompact checkpoint, then the rehydrate after a compaction"
row edit "$HOME_DIR/planting-plan.txt"
row user "Let us write the planting plan for the tomato bed."; row assistant "Started: the plan file has the bed layout." 150000
hook pre-compact '"trigger": "manual"'; RC=$?
[ "$RC" = "0" ] && ok "pre-compact hook exits 0" || no "pre-compact hook exits 0"
OUT="$("$B" cypher "MATCH (d:DiaryEntry {session_id: '$SID'}) RETURN d.action AS action, d.kind AS kind, d.context_tokens AS tokens, d.notes AS notes")"; echo "$OUT"
expect "a checkpoint entry is in the graph" '"action": "Checkpoint before manual compaction", "kind": "checkpoint", "tokens": 150000' "$OUT"
expect "it holds the last message" "planting plan for the tomato bed" "$OUT"
expect "it holds the file edited" "planting-plan.txt" "$OUT"
refuse "no secret in the checkpoint" "FAKEFAKE" "$OUT"
row compact
OUT="$(hook session-start '"source": "compact"')"; echo "$OUT"
expect "rehydrate announces the compaction" "CONTEXT WAS JUST COMPACTED" "$OUT"
expect "the name survives" "You are Pip" "$OUT"
expect "the thread survives: the checkpoint is read back" "planting plan for the tomato bed" "$OUT"
expect "the thread survives: nearest notes" "Tomato planting" "$OUT"
row user "Carry on with the plan."
OUT="$(hook prompt '"prompt": "Carry on with the plan."')"
refuse "the next message does not repeat the recovery" "did not run" "$OUT"

echo "--- 6. hooks never break a session"
OUT="$(printf 'this is not json' | "$B" hook stop; echo "rc=$?")"
expect "bad input: exit 0" "rc=0" "$OUT"
OUT="$(printf '{}' | "$B" hook prompt; echo "rc=$?")"
expect "empty input: exit 0" "rc=0" "$OUT"
OUT="$(printf '{"session_id": "x", "source": "startup"}' | BANANA_BOLT_PORT=17999 BANANA_AUTOSTART=off "$B" hook session-start; echo "rc=$?")"; echo "$OUT"
expect "database unreachable: says so plainly" "database is not running" "$OUT"
expect "database unreachable: exit 0" "rc=0" "$OUT"
echo "the last hook log lines:"; tail -4 "$BANANA_RUNTIME/logs/hooks.jsonl"

echo
echo "Stage 2: $PASS passed, $FAIL failed"
[ "$FAIL" = "0" ]
