---
name: bookend
description: Close a session with one short summary note of what was done, what was decided and what is left open, so that the next session wakes knowing where things stand. Use at the end of a session, or when the person says goodbye, wraps up, or asks for a bookend.
---

# Bookend

The next session starts with no memory of this one except what is in the graph. A bookend is
one short note that tells it where things stand. The wake text at the start of the next session
shows the latest one.

## 1. Dream first, if there is anything to save

If this session learned things that are not in memory yet, run the dream skill first. The
bookend is a summary: it does not replace the notes.

## 2. Write one summary note

Short and factual: about 150 words at most. Three parts, in plain sentences:

- **Done:** what was actually done this session.
- **Decided:** what was decided, naming any engram composed.
- **Open:** what is unfinished, and what you would do next.

If little happened, say so in one line. Do not pad.

    {{BANANA}} remember "Done: ... Decided: ... Open: ..." --when now --kind summary --title "Session summary: a few words on what it was about" --topic session

Always `--kind summary`: that is how the wake text finds it. Always `--when now`.

Write it once. If you need to correct it before the session ends, supersede it:

    {{BANANA}} supersede NOTE_ID "The corrected summary." --when now --reason "what changed"

## 3. Rules

- The summary goes into the graph through `banana remember`. Do not write it to a Markdown
  file or anywhere else.
- No passwords, keys or tokens.
- Be honest about what is open. The next session will trust this note.
- Then tell the person, in one line, that the session is bookended.
