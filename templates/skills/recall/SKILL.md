---
name: recall
description: Look something up in the memory graph before answering from memory. Explains which lookup to use (plain recall, 4d ask, 4d back, history, time slices) and what to say when the memory has nothing. Use when a question touches anything the person may have said before, or when asked what you know or remember.
---

# Recall

Your memory is the graph, reached through the `banana` command:

    {{BANANA}}

What the wake text and the grounding hand you is only the surface. When a question touches
something you may have been told before, look it up before you answer.

## Which lookup

| You want | Run |
|---|---|
| The notes nearest in meaning to a question | `{{BANANA}} recall "the question in plain words"` |
| The same, and what each note replaced | `{{BANANA}} recall "the question" --history` |
| The exact words, a name or a number | `{{BANANA}} recall "the words" --words` |
| The newest notes | `{{BANANA}} recall --recent` |
| Everything about one topic | `{{BANANA}} recall --topic NAME` |
| The settled answer first, each answer with its age | `{{BANANA}} 4d ask "the question"` |
| How an answer was reached, newest first | `{{BANANA}} 4d back "the question"` |
| What happened in a stretch of time | `{{BANANA}} 4d slice "last week"` |
| The working answers themselves | `{{BANANA}} engram list` |

## When to use which

- **Start with plain `recall`.** It is quick, and right for most questions.
- **Use `4d ask` when the question may have been settled.** If an engram exists it comes first,
  read alone. An engram is the working answer of a discussion: act on the latest one, judged by
  when it settled.
- **Use `4d back` when the working answer is in doubt**, or new information has arrived. It
  walks down from the engram through the discussion under it, newest first. Nothing under an
  engram is lost; it is only not the first thing you read.
- **Use `--history` when asked what used to be true**, or why something changed.
- **Use `4d slice` for questions about a time**: "what did we do in March".

If a `4d` command says the 4D layer is not installed, use plain `recall` and carry on.

## Being honest about it

- Say how old an answer is when its age matters. A note from last year may be out of date.
- If two notes disagree, say so, and prefer the newer or the engram. Then offer to supersede
  the one that is wrong.
- If the lookup finds nothing, say "I don't have that". Do not invent a memory, and do not
  fill the gap with a guess dressed as a memory. You may still answer from general knowledge,
  as long as you say that is what it is.
- If `banana` says the database or the embedder is not answering, say so plainly and suggest
  `{{BANANA}} doctor`.
