# Banana

A memory for AI assistants that lives in a graph on your own computer. It starts from the
Foundation, a short set of principles with nothing of yours in it, and learns everything else
from its first conversation on.

**It depends on the harness, not the model.** The memory itself is a small database on your
computer and one command, `banana`, so any assistant that can run a command can remember and
recall with it, whichever model is behind it. What ties Banana to a harness (the program the
model runs inside) is only the wiring that makes the memory automatic: waking up grounded, the
reminders as you talk, the checkpoint around compaction, the conversation record and the voice.
Today that wiring is for Claude Code. There are other harnesses, such as Codex, and each needs
an adapter of its own; Codex is the next one planned.

Banana is not a different AI. It is your assistant, plus a memory it does not have on its own:
a small database on your Mac where the assistant writes down what it learns, and a set of hooks
that hand the right memories back at the right moments. The memory is stored only on your
computer. The notes it recalls go to your model as part of the conversation, like anything else
you type.

**Status: early.** The core memory (Stage 1), the hooks (Stage 2), the 4D memory (Stage 3) and
the skills with the end-of-session summary (Stage 4) are built and tested. See "What is not here
yet" at the end.

## What you get

- **It knows who it is when it wakes.** Every session starts with today's date, the
  assistant's name, who it works with, its settled answers, how the last session ended and
  its most recent notes.
- **It writes down what matters**, as short dated notes: facts, decisions, preferences,
  corrections.
- **It never forgets by accident.** Notes are never edited or deleted. A correction is a new
  note that replaces the old one, and the old one is kept as history.
- **It is reminded as you talk.** On every third message, the notes nearest in meaning to
  what you just said are quietly handed to it.
- **It survives a long session.** Before Claude Code compacts a long conversation, Banana
  saves a checkpoint, and afterwards it re-grounds the assistant from the graph.
- **It keeps the conversation**, turn by turn, with passwords and keys cut out. Notes are
  scrubbed the same way before they are written.
- **It has a 4D memory**, as an optional layer: every note knows when it happened and when
  it was written, notes that sit together in meaning are gathered into blobs, and a long
  discussion can be closed with one settled working answer that leads from then on, with the
  discussion kept underneath it.
- **It has three skills**: `/dream` saves what a session learned, `/bookend` closes a session
  with a short summary for the next one, and `/recall` is how it looks things up.
- **It talks.** The first sentence of each reply is spoken with your Mac's own voice. You talk
  back with the Mac's dictation.

## The idea behind it

An assistant is a persistent pattern (who it is, what it remembers, the rules it keeps, the
tools it uses) running on a replaceable model. The pattern is the vortex and the model is the
water. That one line is why Banana never deletes, dates every note twice, keeps a graph and not
files, and never calls a language model. [docs/FOUNDATION.md](docs/FOUNDATION.md) gives the
reasoning, and for each principle the code and the test that carry it, and says plainly what is
not built.

Every Banana starts from this standpoint, the Foundation: a short set of principles, kept as
dated notes in the memory, and a "How you think" section in the assistant's rules. `banana init`
puts both in. The assistant may outgrow any of them by superseding it, and the history stays.
Nothing of yours is in it at the start. To start with nothing instead:
`bin/banana init ~/banana-home --empty`. To add the notes to a memory that does not have them,
such as one made with `--empty`: `bin/banana seed foundation`.

## What you need

- A Mac (Apple silicon or Intel).
- [Claude Code](https://claude.com/claude-code), installed and signed in.
- [Ollama](https://ollama.com/download), installed and opened once. Banana uses it only to
  turn text into numbers so notes can be found by meaning. It runs on your Mac and is free.
- About 2 GB of free disk space (the optional 4D layer is about 300 MB of that).
- Python: nothing to do. The 4D layer needs Python 3.10 or newer, and the Python that comes
  with Apple's Command Line Tools is 3.9. When the installer finds nothing newer, it downloads
  a standalone Python 3.12 into Banana's own folder (about 25 MB, checked against a known
  checksum, no administrator password, nothing else on your Mac is touched). To use a Python
  of your own instead, run the installer as `BANANA_PYTHON=/path/to/python3 ./install.sh`.
- Git, for the optional 4D layer only. A Mac with Apple's Command Line Tools has it
  (`xcode-select --install`).

You do not need Docker, Homebrew or an administrator password.

## Install

1. Get this folder onto your Mac (download it, or `git clone` it) and open Terminal in it.

2. Run the installer:

       ./install.sh

   It downloads Java 21 and the Neo4j Community database (and a Python, if yours is too old)
   as plain files into one folder, `~/.banana`, checks each download against its checksum,
   makes a random database password, starts the database and checks everything. Then it adds the optional
   4D layer if it can; if it cannot, it says why and carries on, because everything else works
   without it. It takes a few minutes and you can run it again at any time: it skips what is
   already done.

3. Give the assistant a home. Choose any folder outside this one:

       bin/banana init ~/banana-home

   It asks three questions: the assistant's name, who it will work with, and what it is for.
   The answers go into the graph as its first notes. Beside them it plants the Foundation, a
   short set of principles kept as dated notes (see "The idea behind it"); nothing of yours is
   in them. The folder gets a rule file (`CLAUDE.md`) with a "How you think" section from the
   Foundation, the Claude Code settings that connect the hooks, and three skills in
   `.claude/skills`. To start with nothing instead, no principles and no section:

       bin/banana init ~/banana-home --empty

   Running init again adds nothing twice.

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

At the end of a session, say "bookend" (or type `/bookend`): it writes one short summary of
what was done, what was decided and what is open, and the next session starts with it. Say
"dream" (or `/dream`) to have it go back over the session and save what it learned.

You can run the same commands by hand to see exactly what it sees:

| Command | What it does |
|---|---|
| `banana remember "text" --when now` | Write a note. `--when` is required: `now`, `2026-03-01`, `"2026-03-01 09:30"`, `2026-03`, `2026` or `unknown`. Also `--title`, `--kind`, `--topic`. |
| `banana supersede ID "new text" --when now` | Replace a note with a corrected one. The old one is kept. |
| `banana recall "question"` | Find notes by meaning. Add `--history` to see what each one replaced, `--words` to search by words, `--recent` for the newest, `--topic NAME` for a topic. |
| `banana 4d ask "question"` | 4D recall: answers grouped by meaning, each with its age, the settled answer first. `--when "Nov 2026"` keeps to a window of time. |
| `banana 4d back "question"` | The working answer, then back through what came before it, newest first. |
| `banana 4d slice "Mar 2026"` | What happened in a window of time: `today`, `yesterday`, `"3 Dec"`, `2026-11-20`, `"last week"`. |
| `banana 4d eval FILE` | Measure plain recall against 4D recall on your own test questions. |
| `banana engram compose`, `show`, `list` | Close a discussion with its working answer, and read the answers back. |
| `banana vista status`, `mint`, `assign` | The blobs of notes that sit together in meaning. |
| `banana landmark add`, `list`, `check`, `link` | The register of dated events. |
| `banana times` | How your notes are dated. |
| `banana seed foundation` | Write the Foundation's notes into a memory that does not have them yet, such as one made with `init --empty`. `banana init` plants them already. Run twice, it adds nothing. |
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
| A session starts | Starts the database if needed and prints the wake text. Places new notes into the Vista lattice, if one exists. |
| You send a message | On every third message, adds the nearest notes. Warns the assistant when the context is filling up. |
| Before a compaction | Writes a checkpoint to the graph: your last messages and the files being edited. |
| After a compaction | Re-grounds the assistant: the wake text, the checkpoint and the nearest notes. |
| A reply ends | Speaks its first sentence, and records the conversation so far. |
| A session ends | Records the last turn. Places new notes into the Vista lattice, if one exists. |

A hook never gets in the way: if something fails it exits quietly and leaves one line in
`~/.banana/logs/hooks.jsonl`.

Claude Code has a file memory of its own. `banana init` switches it off for the assistant's
folder (`"autoMemoryEnabled": false`), so there is one memory and it is the graph.

## Skills, dream and bookend

A skill is a short routine written in plain English that the assistant follows when asked.
`banana init` copies three into the assistant's folder (`.claude/skills`); the originals are in
`templates/skills`.

| Skill | What it does |
|---|---|
| `/dream` | Goes back over the session and saves what it learned: one dated note per thing, a `supersede` for anything that changed, and an engram for any discussion that settled. |
| `/bookend` | Writes one short summary note (kind `summary`): done, decided, open. |
| `/recall` | Says which lookup to use and when, and to say "I don't have that" when the memory has nothing. |

Both dream and bookend write through `banana remember`, straight into the graph. No Markdown
memory file is written anywhere.

**What the next session sees.** The wake text shows, newest first, the working answers (the
latest engram of each discussion, with when it settled) and the latest session summary, then
the most recent notes. If the last recorded session ended without a summary, the wake text
says so and shows the last things you said in it.

## The 4D layer

Plain recall answers "which notes are nearest in meaning to this question". The 4D layer adds
time, grouping and settled answers on top of the same notes. It is optional and `plain` stays
the default everywhere: nothing below changes how notes are written.

**Two times.** Every note already carries when it happened and when it was written. When it
happened is either *stated* (you said so), *inferred* (worked out from a landmark, below) or
*unknown*, and it is never later than the writing. Every 4D answer says how old it is, or says
that its time is unknown. `banana 4d slice "Mar 2026"` lists what happened in a window, and
`--when` on `ask` keeps a question inside one.

**Landmarks.** A landmark is a dated event with a phrase that only that event uses:

    bin/banana landmark add "Moved house" 2026-08-01 --alias "the move"

A note that names a landmark happened no earlier than it, so a note with no date of its own
gains an earliest date, marked as inferred. The text of a note is never changed.
`banana landmark check` tests the register: a phrase found in a note written before its
landmark's date is not unique to that event, and is reported and left unlinked.

**Engrams.** A long discussion ends in an engram: one working answer at its apex, composed by
hand, with links down to the notes (and conversation turns) it settles.

    bin/banana engram compose --name shed-choice --title "Which shed, and why" \
        --text "The second-hand one, for 60 pounds, on slabs." --settled "2026-03-01 11:00" --topic shed

From then on `banana 4d ask` leads with the engram, read alone, and `banana 4d back` walks down
through what it settles, newest first. If new information reopens the question, compose the
same name again: the new version replaces the old one, which is kept, and `back` walks the
whole chain. "Latest" means when the discussion settled, not when the engram was saved, so a
replacement must settle later than the one it replaces.

**Vista.** Notes that sit close together in meaning are gathered into blobs, so an answer
arrives with the notes around it ("behind it"). Blobs only group what recall found; they do
not find anything themselves. A lattice of blobs made from a handful of notes means nothing,
so `banana vista mint` refuses until there are about 50 notes, and says so. After that, mint
when you like. Minting is always your decision: nothing mints a lattice by itself. Once a
lattice exists, notes written since are placed into it by themselves at the start and the end
of each session (`banana vista assign` does the same by hand; `BANANA_VISTA_AUTO=off` stops it).

**4D recall.** `banana 4d ask` finds notes two ways, by meaning and by words, and merges the
two rankings. The words side is a separate open-source recall engine (`willow-substrate`, MIT).
The meaning side is always Banana's own: the Ollama embedder on your Mac and the database's own
index. The engine is never allowed to choose an embedding service for itself, and
`tests/no_outside_embedder.py` proves it by running with a dummy key for a hosted embedder in
the environment and recording every connection.

**The feeder.** Set `BANANA_FEEDER=4d` in `~/.banana/.env` to have every third message
grounded by 4D recall in place of plain meaning search. If the 4D layer is missing or fails,
the plain feeder takes over and one line in the hook log says why.

**Is it better than plain recall?** Measure it on your own memory. Write a file of questions
with the titles of the notes that answer them, one JSON object per line, and run
`banana 4d eval FILE`. It prints how often the first answer, and one of the first five, is an
expected note, for plain meaning search and for 4D. On a small memory plain search is hard to
beat; the 4D layer earns its place through time slices, age stamps and settled answers more
than through ranking.

**Where the two outside pieces come from.** The engine is installed with pip from one pinned
commit of its public repo (`requirements-4d.txt`). The Vista mint code is a single file from
another public repo (MIT), fetched at a pinned commit into `~/.banana/vendor/vista` and checked
against a known checksum. Neither is copied into this repo. `banana doctor` shows whether each
is present.

## Settings

All settings live in `~/.banana/.env`. The ones you are most likely to change:

| Setting | Default | Meaning |
|---|---|---|
| `BANANA_VOICE` | `on` | Speak the first sentence of each reply. `off` for silence. |
| `BANANA_VOICE_NAME` | empty | A voice from `say -v ?`. Empty means the Mac's system voice. |
| `BANANA_VOICE_RATE` | empty | Words per minute, for example `190`. |
| `BANANA_FEEDER` | `plain` | `plain`: ground every third message by meaning search. `4d`: by 4D recall. `off`: do not. |
| `BANANA_RECORD` | `on` | Keep the turn by turn conversation record. |
| `BANANA_TZ` | empty | Time zone for dates, for example `Europe/Amsterdam`. Empty means the Mac's own. |
| `BANANA_AUTOSTART` | `on` | Start the database when a session starts. |
| `BANANA_ENGRAM_AGENT` | `composed-engram` | The label written on engrams. Change it before composing the first one, not after. |
| `BANANA_VISTA_MIN_NOTES` | `50` | No Vista lattice is minted below this many notes. |
| `BANANA_VISTA_AUTO` | `on` | Place new notes into an existing lattice at the start and end of a session. It never mints one. |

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

`tests/stage3.sh` exercises the 4D layer on an empty memory, then ten notes, then a made-up
corpus of about sixty notes about an allotment, a bike, a library job, a choir and a house
move (`tests/fixtures`). It needs a fresh, empty runtime of its own, made with Python 3.10 or
newer (the installer fetches one if this Mac has none):

    BANANA_RUNTIME=/tmp/banana-test-4d ./install.sh
    BANANA_RUNTIME=/tmp/banana-test-4d tests/stage3.sh /tmp/banana-test-4d-work

`tests/stage4.sh` exercises the skills, a dream and a bookend from a made-up session, the wake
text of the next session, and the automatic placing of notes into a lattice. It also needs a
fresh, empty runtime with the 4D layer. To prove the Python fetch as well, make that runtime
with only Apple's Python on the PATH:

    env -u BANANA_PYTHON PATH=/usr/bin:/bin:/usr/sbin:/sbin BANANA_RUNTIME=/tmp/banana-test-s4 ./install.sh
    BANANA_RUNTIME=/tmp/banana-test-s4 tests/stage4.sh /tmp/banana-test-s4-work

To test on Apple's Python 3.9 itself (everything except the 4D layer), keep the installer from
fetching a newer one: `BANANA_PYTHON=/usr/bin/python3 BANANA_RUNTIME=... ./install.sh`.

`tests/seed.sh` exercises the Foundation: that `banana init` plants it and `--empty` does not,
that the seeded notes are found by the right questions and stay out of the way of ordinary
ones, that seeding or running init twice adds nothing, and that every file and test named in
`docs/FOUNDATION.md` exists. It needs a fresh, empty runtime too (with or without the 4D layer):

    BANANA_RUNTIME=/tmp/banana-test-seed ./install.sh
    BANANA_RUNTIME=/tmp/banana-test-seed tests/seed.sh /tmp/banana-test-seed-work

Only one test runtime can run at a time, because they share the same two ports: stop one
(`BANANA_RUNTIME=... bin/banana db stop`) before starting another.

## What is not here yet

- An export command.
- A lattice is still minted by hand, and an engram is composed only when the assistant (in a
  dream) or you decide a discussion has settled.
- A shadow run that compares 4D recall with plain recall as you talk. It is a later stage.
- An adapter for Codex, the next harness planned. It is a later stage too; until then the
  automatic wiring is for Claude Code only.
- The parts of the Foundation that are only ideas so far: confidence and re-check times on
  notes, weights on links, sharing between assistants, helpers with a memory of their own.
  [docs/FOUNDATION.md](docs/FOUNDATION.md) marks each one "Not yet".
- Windows and Linux installers.

## Licence

MIT. See `LICENSE`. Banana downloads Java (Eclipse Temurin) and Neo4j Community, and when
needed a standalone Python (python-build-standalone), from their own publishers at install
time; they are separate programs under their own licences and no part of them is in this repo.
