# Banana

An assistant for Claude Code whose memory lives in a graph on your own computer. It starts
empty and learns from its first conversation.

Banana is not a different AI. It is Claude Code, plus a memory that Claude Code does not have
on its own: a small database on your Mac where the assistant writes down what it learns, and a
set of hooks that hand the right memories back at the right moments. Nothing in that memory
leaves your computer.

**Status: early.** The core memory (Stage 1) and the hooks (Stage 2) are built and tested. The
richer recall tools, the skills and the public release are still to come. See "What is not
here yet" at the end.

## What you get

- **It knows who it is when it wakes.** Every session starts with today's date, the
  assistant's name, who it works with and its most recent notes.
- **It writes down what matters**, as short dated notes: facts, decisions, preferences,
  corrections.
- **It never forgets by accident.** Notes are never edited or deleted. A correction is a new
  note that replaces the old one, and the old one is kept as history.
- **It is reminded as you talk.** On every third message, the notes nearest in meaning to
  what you just said are quietly handed to it.
- **It survives a long session.** Before Claude Code compacts a long conversation, Banana
  saves a checkpoint, and afterwards it re-grounds the assistant from the graph.
- **It keeps the conversation**, turn by turn, with passwords and keys cut out.
- **It talks.** The first sentence of each reply is spoken with your Mac's own voice. You talk
  back with the Mac's dictation.

## What you need

- A Mac (Apple silicon or Intel).
- [Claude Code](https://claude.com/claude-code), installed and signed in.
- [Ollama](https://ollama.com/download), installed and opened once. Banana uses it only to
  turn text into numbers so notes can be found by meaning. It runs on your Mac and is free.
- Python 3.9 or newer. A Mac with Apple's Command Line Tools already has it. If the installer
  says Python is missing, run `xcode-select --install`, wait for it to finish, and try again.
- About 1.5 GB of free disk space.

You do not need Docker, Homebrew or an administrator password.

## Install

1. Get this folder onto your Mac (download it, or `git clone` it) and open Terminal in it.

2. Run the installer:

       ./install.sh

   It downloads Java 21 and the Neo4j Community database as plain files into one folder,
   `~/.banana`, checks both downloads against their published checksums, makes a random
   database password, starts the database and checks everything. It takes a few minutes and
   you can run it again at any time: it skips what is already done.

3. Give the assistant a home. Choose any folder outside this one:

       bin/banana init ~/banana-home

   It asks three questions: the assistant's name, who it will work with, and what it is for.
   The answers go into the graph as its first notes. The folder gets a rule file (`CLAUDE.md`)
   and the Claude Code settings that connect the hooks.

4. Start talking:

       cd ~/banana-home && claude

   The first time, Claude Code asks whether to trust the folder and its hooks. Say yes.

If anything seems wrong, at any time:

    bin/banana doctor

It checks each part and tells you in plain words what to fix.

## Using it

Mostly you just talk. The assistant decides what is worth remembering and writes it down. You
can also tell it "remember that" or "that is wrong now, correct it", and ask "what do you know
about ...".

You can run the same commands by hand to see exactly what it sees:

| Command | What it does |
|---|---|
| `banana remember "text" --when now` | Write a note. `--when` is required: `now`, `2026-03-01`, `"2026-03-01 09:30"`, `2026-03`, `2026` or `unknown`. Also `--title`, `--kind`, `--topic`. |
| `banana supersede ID "new text" --when now` | Replace a note with a corrected one. The old one is kept. |
| `banana recall "question"` | Find notes by meaning. Add `--history` to see what each one replaced, `--words` to search by words, `--recent` for the newest, `--topic NAME` for a topic. |
| `banana wake` | Print what the assistant is told at the start of a session. |
| `banana doctor` | Check that everything works. |
| `banana db start`, `stop`, `status` | Start, stop or check the database. |
| `banana cypher "MATCH ..."` | Ask the graph a read-only question in Cypher. |
| `banana say "words"` | Test the voice. |

`banana` here means `bin/banana` in this folder. To type just `banana` anywhere, link it into
a folder on your PATH, for example: `ln -s "$PWD/bin/banana" /usr/local/bin/banana`.

## How the memory works

**Notes.** Each note is one node in the graph with its text, a title, a kind, and two times:
when the thing happened (as exactly as you know: to the minute, the day, the month, the year,
or unknown) and when the note was written. Banana refuses a note with no stated time, so a
guess never passes for a date.

**Superseding.** `supersede` writes a new note and links it to the old one. Recall shows only
the current version unless you ask for `--history`. Nothing is edited in place and nothing is
deleted. Every part of Banana reaches the database through one small client
(`banana/client.py`) that refuses any query containing a delete.

**Finding by meaning.** Each note is turned into 768 numbers by the `nomic-embed-text` model
running in Ollama on your Mac. A question is turned into numbers the same way, and the
database finds the nearest notes. If Ollama is not running, notes are still saved, and recall
falls back to searching by words.

**The hooks.** `banana init` connects five of Claude Code's hooks:

| When | What Banana does |
|---|---|
| A session starts | Starts the database if needed and prints the wake text. |
| You send a message | On every third message, adds the nearest notes. Warns the assistant when the context is filling up. |
| Before a compaction | Writes a checkpoint to the graph: your last messages and the files being edited. |
| After a compaction | Re-grounds the assistant: the wake text, the checkpoint and the nearest notes. |
| A reply ends | Speaks its first sentence, and records the conversation so far. |

A hook never gets in the way: if something fails it exits quietly and leaves one line in
`~/.banana/logs/hooks.jsonl`.

Claude Code has a file memory of its own. `banana init` switches it off for the assistant's
folder (`"autoMemoryEnabled": false`), so there is one memory and it is the graph.

## Settings

All settings live in `~/.banana/.env`. The ones you are most likely to change:

| Setting | Default | Meaning |
|---|---|---|
| `BANANA_VOICE` | `on` | Speak the first sentence of each reply. `off` for silence. |
| `BANANA_VOICE_NAME` | empty | A voice from `say -v ?`. Empty means the Mac's system voice. |
| `BANANA_VOICE_RATE` | empty | Words per minute, for example `190`. |
| `BANANA_FEEDER` | `plain` | `plain`: ground every third message by meaning search. `off`: do not. (`4d` is reserved for the richer recall still to come, and behaves as `plain` for now.) |
| `BANANA_RECORD` | `on` | Keep the turn by turn conversation record. |
| `BANANA_TZ` | empty | Time zone for dates, for example `Europe/Amsterdam`. Empty means the Mac's own. |
| `BANANA_AUTOSTART` | `on` | Start the database when a session starts. |

To keep everything somewhere other than `~/.banana` (another disk, say), set `BANANA_RUNTIME`
before running the installer and `banana init`: `BANANA_RUNTIME=/path/to/folder ./install.sh`.

## The database

Neo4j runs as an ordinary background program from `~/.banana/neo4j`. It listens only on your
own computer (127.0.0.1, ports 17687 and 17474), uses a small amount of memory, and has usage
reporting switched off.

    bin/banana db start
    bin/banana db stop
    bin/banana db status

It does not start by itself after a restart of the Mac; the first session you open starts it
(that first start takes a few seconds).

## Privacy

- Your notes, the conversation record and the database password are all in `~/.banana`.
  None of it is in this repo, and none of it is sent anywhere by Banana.
- Your conversations still go to Anthropic through Claude Code, as they would without Banana.
- The conversation record cuts out anything shaped like a key or a password before storing
  it. It cannot recognise a secret that looks like an ordinary word, so treat `~/.banana` as
  private. Set `BANANA_RECORD=off` if you would rather not keep the record at all.
- The append-only rule is held by Banana's own code. It protects against mistakes, not
  against someone who opens the database another way.

## Backing up, and starting again

Your whole memory is the folder `~/.banana/neo4j/data`. To back it up, stop the database
(`bin/banana db stop`) and copy `~/.banana`. To wipe everything and start again, stop the
database and delete `~/.banana`: that deletes the memory for good.

## Testing

`tests/stage1.sh` and `tests/stage2.sh` exercise the core and the hooks with made-up notes (a
garden, a bike repair, a reading list). They write test notes into whatever memory they are
pointed at, so run them only against a throwaway runtime folder:

    BANANA_RUNTIME=/tmp/banana-test ./install.sh
    BANANA_RUNTIME=/tmp/banana-test tests/stage1.sh
    BANANA_RUNTIME=/tmp/banana-test tests/stage2.sh /tmp/banana-test-work

The voice is rendered to a sound file during the tests, never played.

## What is not here yet

- Richer recall: time slices, landmarks, clusters of related notes and composed summaries.
- A keyword-plus-meaning search, an export command and a session summary at the end of a day.
- Skills (short guided routines) for the assistant.
- Windows and Linux installers.

## Licence

MIT. See `LICENSE`. Banana downloads Java (Eclipse Temurin) and Neo4j Community from their
own publishers at install time; they are separate programs under their own licences and no
part of them is in this repo.
