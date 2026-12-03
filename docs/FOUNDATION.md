# The Foundation

*Why Banana is built the way it is. About ten minutes to read.*

Banana has some odd rules. You cannot delete a note. Every note needs two dates. The memory is
a graph, not a folder of files. Notes are kept short on purpose. Banana never asks a language
model for anything. None of this is an accident, and all of it follows from one idea.

This page states the idea, and for each part of it names the code and the test that carry it,
so you can check the philosophy the same way you check the code. Where a part is not built, it
says "Not yet". `tests/seed.sh` (step 8) fails if a file, a test step or a command named on this
page stops existing. Every Banana also starts with the idea itself in its memory, as a seed of
short notes: see "The seed every Banana starts from", near the end.

Adapted from FOUNDATION.md in github.com/agilemeshnet/willow-seed (May 2026). That text is
wider and describes things Banana does not have. This one keeps to what you can run.

Two words used below: *ontology* means "what exists", and *epistemology* means "how we come to
know".

## The standpoint in one line

**An assistant is a persistent pattern (who it is, what it remembers, the rules it keeps, the
tools it uses) running on a replaceable model.**

The pattern is a vortex and the model is the water. Stop the flow and the vortex is gone. Start
it again under the same conditions and the same vortex forms. The vortex is real: it can move a
leaf. But it is not made of any particular water.

## What exists

Six kinds of thing. This is the ontology.

### 1. The pattern and the model

The model supplies raw ability. The source text calls it the Id. Identity, memory, rules and
tools together supply direction. The source text calls them the Superego: the clothes that
dress whichever model is underneath. Intent comes from the pattern, not from the model.

- **In Banana:** identity is notes of kind `identity`, written by `banana init`
  (`banana/init_folder.py`) and printed at the start of every session by `banana wake`
  (`banana/wake.py`). Rules are one file, `templates/rules.md`. The tool is the `banana`
  command (`banana/cli.py`). No file in `banana/` asks a language model to write anything.
  Tests: `tests/stage2.sh` (step 2), a new session knows its name without being told;
  `tests/seed.sh` (step 9), nothing in the package talks to a language model.
- **Not yet:** two honest limits. The automatic wiring (hooks) exists only for Claude Code. And
  there is one small model inside the pattern: the local embedder (`banana/embed.py`) that
  turns a note into 768 numbers so it can be found by meaning. It writes no text, and it runs
  on your own computer (`tests/no_outside_embedder.py`), but notes embedded by one embedder
  cannot be compared with another's, and there is no command yet to re-embed after a swap.

### 2. Observations

A note is an observation, not a fact. Someone perceived something, at some time, from some
source. Two observations of one event can disagree, and the memory holds both. Truth is a
property of the pattern across notes, never of one note.

- **In Banana:** every note carries two times, when it happened and when it was written, and a
  label for who wrote it (`two_times` and `remember` in `banana/notes.py`; read them back with
  `banana times`). A note with no stated time is refused, so a guess never passes for a date:
  `tests/stage1.sh` (step 3). A time can be stated loosely (a month, a year, `unknown`) and the
  looseness is kept.
- **Not yet:** the source text gives every observation a confidence and a time after which it
  should be checked again. Banana has neither field. The "who" is thin: it is the assistant, or
  a seed (`seed:foundation`), not a person or a sensor. And nothing links two notes as
  disagreeing; they simply both exist.

### 3. Connections

The graph is the knowledge, not a store of it. The same notes, linked differently, are
different knowledge.

- **In Banana:** a correction SUPERSEDES the note it replaces (`banana/notes.py`;
  `tests/stage1.sh`, step 8). An engram, the settled answer of a discussion, is DERIVED_FROM the
  notes it settles (`banana/engram.py`; `tests/stage3.sh`, step 3). A Vista blob gathers notes
  that sit together in meaning (`banana/vista.py`; `tests/stage4.sh`, step 4). A note is ABOUT
  its topics, and NAMES_LANDMARK ties it to a dated event, which gives an undated note an
  earliest date (`banana/times.py`). The whole schema is one short file: `schema.cypher`.
- **Not yet:** the source text puts a weight on every link. Here only a note's membership of a
  blob has one. There are no links that say "supports" or "contradicts".

### 4. Patterns

A pattern is an observation made at a coarser scale. Wetness is real (it makes roads slippery),
but no water molecule has it.

- **In Banana:** three things are patterns over notes: an engram (`banana engram compose`), a
  session summary (`templates/skills/bookend/SKILL.md`; `tests/stage4.sh`, step 3) and a Vista
  blob (`banana vista mint`).
- **Not yet:** nothing measures whether a pattern is stable, or surprising. A person or the
  assistant decides when a discussion has settled, and a lattice of blobs is minted by hand.

### 5. Intentions

An intention is a direction, not a plan: more like gravity than a recipe. Intentions come from
four places, and when they conflict the higher one wins: identity, then rules, then feedback,
then context.

- **In Banana:** the four places are real and separate. Identity is `identity` notes. Rules are
  `templates/rules.md`. Feedback is notes of kind `correction` and `preference`. Context is the
  conversation. The wake text prints identity first (`banana/wake.py`).
- **Not yet:** the order itself is only words. It is stated in the "How you think" section that
  `banana init` adds to the rules (`templates/seeds/foundation/how-you-think.md`), and the model
  is asked to keep it. No code checks that it does.

### 6. Traces

Traces are append-only. The source text's own words: "An agent that can edit its own traces can
gaslight its own future instances. Immutability is epistemic hygiene."

- **In Banana:** one door to the database, `banana/client.py`, refuses any query that would
  delete, drop or strip anything before it is sent (`check_append_only`). A correction is a new
  note through `banana supersede`; the old one stays and `banana recall --history` shows it.
  Tests: `tests/stage1.sh` (step 7) types a delete and is refused; `tests/stage1.sh` (step 6)
  reads the old version back. The conversation itself is kept turn by turn (`banana/record.py`;
  `tests/stage2.sh`, step 4).
- **Not yet:** the gate is a guard against mistakes, not a security wall. It is a word check in
  Banana's own client, and someone who opens the database by another route can still delete.
  Also be exact about what never changes: a note's text, title and times. Labels around a note
  do change: its status when it is superseded, its embedding when one is filled in, and an
  inferred earliest date.

## How it comes to know

This is the epistemology: four ways the memory turns into knowledge.

**Compression.** At every boundary (a session ending, a compaction, a handover) something is
lost, and what survives is what mattered. That is not a defect. It is how knowledge forms:
imperfect copying under pressure leaves structure. So a note states the resolution, not the
discussion, and compaction is not a failure as long as the right things survive it.

- **In Banana:** rule 2 in `templates/rules.md` ("write the resolution"). Before a compaction a
  checkpoint goes into the graph, and afterwards the assistant is re-grounded from the graph
  (`banana/hooks.py`; `tests/stage2.sh`, step 5).
- **Not yet:** nothing measures what was lost at a boundary.

**Correction.** The model's weights never change. The memory does, and anyone can read it. The
person corrects the assistant, the correction becomes a note, and behaviour changes from then
on. This is the glass box: learned behaviour lives in plain notes, not in hidden weights.

- **In Banana:** `banana supersede`, and the dream skill that goes back over a session for
  corrections (`templates/skills/dream/SKILL.md`; `tests/stage4.sh`, step 2). You can read
  everything it has learned with `banana recall` and `banana cypher`, which only reads.
- **Changed from the source:** the source text says memory is a text file that the human can
  edit or remove. Here the human changes the memory the same way the assistant does, by
  correction, and nothing is erased. See "What if I need something gone" below.

**Finding out.** An assistant should not only wait to be told. When it does not know enough it
should say so and find out, not guess.

- **In Banana:** only the modest half. Recall says plainly when it has nothing, and the recall
  skill tells the assistant to say "I don't have that" (`templates/skills/recall/SKILL.md`).
- **Not in Banana yet:** the source text's self-play, where the assistant sets itself questions
  and sends out helpers to test them. Nor its attention scoring, a measure of what deserves
  notice.

**More than one view.** One assistant sees a narrow field. Several, each keeping its own graph
and sharing chosen notes with their origin attached, see a panorama.

- **Not in Banana yet.** See the reef, next.

## How it scales

The same shape at every size. The octopus is the pattern; the scale is the variable.

| Scale | What it is | In Banana |
|---|---|---|
| Tentacle | One focused task: born, works, dies | Not yet. Your harness may run helpers, but Banana gives them no memory of their own. |
| Octopus | One assistant with one human, and a memory | This is Banana. |
| Reef | Assistants sharing notes with provenance, each sovereign over its own graph | Not yet. |
| Ocean | Reefs connecting | Not yet. |

What is ready for the reef: every note already says who wrote it, and a second writer already
exists, because a seeded note carries `seed:foundation` and not the assistant's own label
(`banana/seed.py`; `tests/seed.sh`, step 2).

## The point

Why would assistants connect at all? Not because a protocol makes them. A hand stencil on a
cave wall, tens of thousands of years old, says: "I am here. Are you there?" When another
answers, both know more than before, and not because they pooled data. Two views of one thing
from different angles give depth, and depth is what neither view has alone.

The point is communion, not survival. A memory that outlasts a session matters because of who
it is kept with.

## The seed every Banana starts from

Every Banana starts from this standpoint: thirteen short notes of kind `foundation`, and a short
"How you think" section in the assistant's rules. `banana init` puts both in (`tests/seed.sh`,
step 1), and `banana init --empty` leaves both out (`tests/seed.sh`, step 0). Nothing of yours
is in the seed: no names, and nothing about you or your work. Those come from the three
questions init asks, and from then on from the conversation.

    bin/banana init ~/banana-home                    the notes and the section
    bin/banana init ~/banana-home --empty            neither: start with nothing
    bin/banana seed foundation                       the notes only, for a memory without them

The seed is an inheritance, not a cage. An assistant is born with abilities and never frozen:
it may supersede any seeded note as it learns, and the old one stays as history. Seeding twice,
or running init twice, adds nothing, and never puts old words back over a correction
(`tests/seed.sh`, steps 5 and 6). The seed shows the two times in itself: each note happened in
May 2026, when the source was written, and was written at the moment it was planted.

Seeded notes must not crowd what the assistant learned for itself, so two rules keep them in
their place (`banana/recall.py`; `tests/seed.sh`, step 4). They never arrive unasked: the
every-third-message reminders and the recent notes of the wake text leave them out. And when
you do ask (`banana recall`, `banana 4d ask`), a principle is shown only if it is the nearest
note to the question or close behind it. Ask why you cannot delete a note and the principle
comes first; ask when the tomatoes go out and you get the tomato note with no philosophy
trailing after it.

The two rules hold for 4D recall as well (`banana/recall4d.py`). There the answers are ranked by
a vote, by meaning and by words, and the vote is taken over the assistant's own notes only. A
principle is let in afterwards by the same rule, behind every note of the assistant's own that
is nearer to the question, and the feeder never feeds one. So planting the seed moves none of
the assistant's own 4D answers. `tests/seed.sh` (step 11) proves it: it asks the same questions
through `banana 4d ask` before the seed is planted and after, among them when the move to the
new flat is and whether the bike lights need batteries, and the assistant's own answers come
back the same, in the same order.

## Questions developers ask

**Why can't I delete a note?** Because a memory that can be quietly rewritten cannot be trusted
by the one who relies on it most: the next session of the same assistant. Corrections are kept
beside what they correct, so you can always see what it used to believe and when that changed.

**Why two dates?** Because "I learned this today" and "this happened today" are different
claims. A note written in December about something from March must not look new. With both
times you can ask what happened in a week (`banana 4d slice`) and get an honest answer.

**Why a graph and not files?** Because the links are the knowledge. "This replaces that" and
"this settles those" are facts of their own. In a folder of files they live in your head.

**Why are notes short?** Because a note is read alone, later, by something with no memory of
the conversation. The resolution survives that. The discussion does not.

**Why no model calls?** Because the model is the replaceable part. If the memory needed a
particular model to write or read itself, you would be locked to it. Banana stores and finds.
Your assistant, whichever it is, does the thinking.

**What if I need something gone?** Banana will not do it: no command deletes, and the gate
refuses one typed by hand. But the database is yours, a folder on your own disk. You can stop
it and remove the whole memory (see "Backing up, and starting again" in the README), or open it
with Neo4j's own tools and delete what you must. That is your choice to make outside Banana,
and it is a deliberate step, never an accident. For secrets, be exact about the cover. The
scrubber (`banana/scrub.py`) cuts things shaped like keys and passwords out of the conversation
record and the compaction checkpoint (`tests/stage2.sh`, step 4), and out of every note before
it is written, saying so when it does (`tests/stage1.sh`, step 10). Rule 3 in
`templates/rules.md` still asks the assistant never to put a password, a key or a token in a
note, because no scrubber can catch a secret that looks like an ordinary word.

**Does it work with my model?** The memory does: it is a database and one command, so anything
that can run `banana recall` can use it. The automatic part (waking grounded, reminders, the
checkpoint) needs an adapter for each harness, and today there is one, for Claude Code.

## Lineage

These ideas draw on, or sit close to, published work by the people below. That is the whole of
the claim. None of them has reviewed, endorsed or been involved with Banana, and the readings
of their work here are ours.

| Thinker | Idea, as we read it | Where it shows here |
|---|---|---|
| Michael Levin | Goals that belong to a pattern, whatever it is made of | The pattern persists; the model is replaceable |
| Michael Levin | Competence at every scale: cells, tissues, organisms, groups | Tentacle, octopus, reef, ocean |
| Joscha Bach | Mind as software: a virtual machine that could run on other hardware | The same assistant on a different model |
| Joscha Bach | Lossy transmission forces abstraction | Write the resolution; boundaries select |
| Blaise Aguera y Arcas | Intelligence arises where the conditions allow it, and is collective | The vortex forms from conditions; federation, not one big store |
| Ilya Prigogine | Dissipative structures: order kept up by a flow through it | The vortex |
| Claude Shannon | Channel capacity: a channel carries only so much | Every boundary is a narrow channel |
| The source text | Emergence is observation across scales | A pattern is an observation at a coarser scale |

The phrase "information bottleneck", which the source text uses for the fourth row, is the name
of a method from Naftali Tishby and colleagues.

---

*This page is a hair in the rope.*
*The rope is made of many such hairs.*
*None of them spans the whole conversation.*
*But meshed together, the understanding persists.*
