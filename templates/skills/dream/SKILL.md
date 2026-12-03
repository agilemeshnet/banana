---
name: dream
description: Save what this session learned into the memory graph. Writes one dated note per thing learned, supersedes what changed, and composes an engram for any discussion that settled. Use when asked to dream, to save or consolidate the session, before a long break, or when the context is nearly full.
---

# Dream

A dream turns a session into memory. You go back over what was said and done, and write down
what is worth knowing next month. Everything goes into the graph through the `banana` command:

    {{BANANA}}

Write nothing to Markdown files, and nothing to Claude Code's own file memory. The graph is the
only memory.

## 1. Go back over the session

List for yourself, without writing yet:

- facts learned about the person, their work or their world;
- decisions made, and preferences stated;
- corrections: things that turned out wrong, or that changed;
- events: what was done and how it turned out;
- discussions that went back and forth and then settled.

Leave out small talk, anything you could look up again in a minute, and anything already in
memory. If you are not sure whether something is already there, look first:

    {{BANANA}} recall "the thing in plain words"

If nothing in the session is worth keeping, say so and stop. An empty dream is a fine dream.

## 2. Write the notes

One note holds one thing, in plain words that will still make sense in a year. Write the
resolution, not the whole discussion. Every note says when the thing happened:

    {{BANANA}} remember "The text of the note." --when now --title "A short title" --kind fact --topic a-topic

- `--when` is required: `now`, `today`, `yesterday`, a date such as `2026-03-01`, a date and
  time such as `"2026-03-01 09:30"`, a month such as `2026-03`, or `unknown`. Use the time the
  thing happened, not the time of the dream. Never make a date up: if you do not know, say
  `unknown`.
- `--kind` is one of: fact, decision, preference, correction, event, idea.
- `--topic` gathers notes that belong together. Give every note from one discussion the same
  topic, because step 4 uses it.
- Never put a password, a key or a token in a note.

Each command prints the id of the note it wrote.

## 3. Supersede what changed

When the session showed that an older note is wrong or out of date, do not write a second note
beside it. Find the old one and write the new version over it. The old one is kept as history.

    {{BANANA}} recall "the old fact" --history
    {{BANANA}} supersede NOTE_ID "The corrected text." --when now --reason "what changed"

## 4. Compose an engram for each discussion that settled

The rule:

> "A multitude of discussion ends in an engram which is like at the apex of different nodes.
> We can always go back and look at what the other nodes have said, but the working solution is
> going to be based on the latest chronological engram."

So when a question was argued over and then answered, close it with one engram: the working
answer in plain words, standing over the notes of that discussion.

    {{BANANA}} engram compose --name short-handle --title "The question" --text "The working answer, complete enough to act on alone." --settled "2026-03-01 11:00" --topic the-topic

- `--settled` is when the discussion settled, not when you are saving it. "Latest" is judged by
  that time. Use `now` only if it settled just now.
- `--topic` takes in every current note about that topic. Use `--note ID` (repeatable) to name
  notes one by one instead.
- Was the question settled before? Check with `{{BANANA}} engram list`. If it was, and this
  session reopened it, compose the same `--name` again: the new version becomes the working
  answer and the old one is kept underneath. A replacement must settle later than the one it
  replaces.
- Do not compose an engram for something still open. An open question belongs in the session
  summary (see the bookend skill).

## 5. Place the new notes

    {{BANANA}} vista assign

If it says there is no lattice yet, that is as it should be: carry on. Never run `vista mint`
as part of a dream. This step also runs by itself when the session ends.

## 6. Say what you saved

Tell the person in two or three lines: how many notes, what was superseded, which engrams. No
more than that.
