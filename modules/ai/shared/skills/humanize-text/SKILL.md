---
name: humanize-text
description: Edits an existing text, such as a report or a document, so its reader gets it on the first read and it sounds like a person wrote it, in English or PT-BR, without changing its facts. Use for humanize, de-AI. NOT for a message under the user's name (write-message) or a digest (tldr).
argument-hint: "[text, file path, or empty for the latest draft]"
allowed-tools: Bash(cat *), Bash(ls *), Read, Grep, Glob, Write, Edit, Skill
---

# Humanize

Edit a text that already exists, so that its reader understands it on the first read and it sounds like a person wrote it. Change how the text says things. Cut only what the table in step 3 tells you to cut, and never add a fact.

A text with no stock phrase in it can still fail, because the reader does not know a name or cannot tell what is asked. So start from the reader, not from a list of forbidden words.

## 1. Settle what you are editing

- **The text** is `$ARGUMENTS`, as a file path or as the text itself. With no argument, take the latest draft in the conversation.
- **The reader and the place** come from the request or the conversation. Say in one sentence who reads it and what they already know. Ask only when you cannot tell.
- **Whose words they are.** A message, a comment, or a post, an essay or a document section with the user's own opinion or experience belongs to `write-message` when it goes out under their name. When that skill is listed, stop and hand it the text as a rough draft, unless another skill or the project's instructions sent the text here. Every other text only has to be clear, so give it no personal voice.
- **The caller's limits** win over every rule here. A limit can be a fixed opening, a maximum length, a label that must stay, or an order to cut nothing. A batch comes back in the same order, with the same number of items.

## 2. Read the rules

Read `~/.config/ai/common/references/writing.md`, even if you read it earlier in the session, because it is easy to drift from it in a long one. For Portuguese, also read `{baseDir}/references/portuguese.md`.

## 3. Mark what stops the reader

Read the text once as that reader and mark each place that fails.

| What stops the reader | What to do |
|---|---|
| A label from the writer's own work, or a real name the reader has never seen | Replace the label with what the thing is. Keep the real name and say once what it is |
| The point or the request arrives late | Move it to the first sentence |
| Fragments, arrows, missing words, three nouns in a row | Write the full sentence, with a person or a system doing something |
| Points in a row with no link between them | Say how each follows from the last when the text shows it, group the ones that belong together, and put a question beside the fact it is about |
| A description of parts | Start from when the reader would use the thing, and tell what happens then |
| How the work was done, what was tried, assurance that it was careful | Cut it. Keep what was not checked, and how a result was checked when the reader has to trust it |
| A claim with nothing behind it, such as "improves reliability" | Give the fact, if the source has it, or cut the claim |
| Bullets, bold labels or headings in a short message to a person | Turn them into sentences |
| Stock phrases: "it is worth noting", "robust", "seamless", "not just X but Y", a closing recap, an offer of more help | Cut them, or say the fact they stand in for |

One stock phrase, a formal word or a long sentence proves nothing alone. Change it when it costs the reader something.

## 4. Rewrite what you marked

Leave the sentences that already work. When most of the text fails, write it again from its facts. Do this once: every extra round flattens the text and moves its meaning.

Replace invisible and non-breaking spaces with normal ones, unless the place needs them. Copy quotations, code, commands, paths, error messages, identifiers and links exactly. Keep the writer's own words when their meaning is clear, even where a native speaker would choose others. Never add mistakes, slang or short sentences to make a text seem human.

## 5. Check the facts

Compare the result with the original. Every number, name, date and quotation that is still there is the same. Every claim is as sure as it was: a maybe is still a maybe. Nothing is new. When the reader needs a fact that the text does not have, say that it is missing and do not invent it.

## 6. Ask a cold reader when a misreading is expensive

Do this for a text that people outside the work will act on and that cannot be taken back, when you can start a fresh agent. Give it only the text and who the reader is. Ask what happened, what the reader must do and by when, and which sentence it had to read twice. It reports and does not rewrite. Fix the places it got wrong.

## 7. Return it

Return the edited text with no introduction and no list of changes. Edit a file in place when the caller asked for that.

When you cut a fact, when one is missing, or when the caller's limits kept you from a cut, say so in one or two sentences after the text, or in your reply when the text is in a file.
