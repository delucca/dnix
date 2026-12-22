---
name: write-message
description: Drafts or rewrites a text the user sends under their own name, in their voice - a Slack message, an email, a review, ticket or doc comment, a post. Never posts. Use for "what should I reply", "draft a message", or a draft of theirs to make shorter or more human. NOT for a PR body (open-pull-request) or ticket (write-ticket).
argument-hint: "[what to say, where it goes, who reads it]"
allowed-tools: Read, Edit, Bash(git *)
---

# write-message

Draft one text for the user to send as their own words: a Slack message, an email, a comment on a review, a ticket or a document, or a longer post. It succeeds when someone who knows the user cannot tell that they did not type it.

Another skill can call this one with the facts of step 1. When a question comes up and nobody can answer it, return the question instead of a draft built on a guess.

## When not to use

- A reference text, even when the user signs it: a pull request description (`open-pull-request`), a ticket (`write-ticket`) or a README. A text that states the user's own opinion or experience does belong here, whatever its length.
- Your own reply or report to the user, which the WRITING rules of the global instructions cover.
- A text that does not go out under the user's name: `humanize-text`.

## The corpus

How the user writes lives in a folder they own. Read `~/.config/ai/settings/write-message.json` first: its `corpus` field is that folder's absolute path, written `$CORPUS` below. If the file or the field is missing, stop and tell the user to set `dnix.ai.skills.write-message.settings.corpus`.

Without `$CORPUS/voice.md` there is no voice to write in: stop and point the user at `{baseDir}/references/corpus.md`, which says what each file holds. When any other file is missing, go on and say so under the draft.

## 1. Settle the situation

Take these from the request, the calling skill, the conversation or the thread being answered. Ask only for what you cannot find, in one question.

- **Where it goes:** a direct message, a thread, a channel, an email, a review, a ticket or a document.
- **Who reads it,** counting people in copy and anyone it may be forwarded to. The less they know, the more the message has to explain.
- **What the reader should do next, and by when.**
- **The facts, and the position the user takes.** When the position is missing or unclear, such as approve or block, ask. Never choose it for the user.

Read what the message answers before you write. For advice on someone's work, read the work itself, and say under the draft what you only skimmed. A rough draft from the user holds the facts and the position, so keep its wording where it fits. From a draft that an agent wrote, take only the facts and the position, and write again.

## 2. Read how the user writes

Read in this order, because the sound of the examples has to come first and the rules only explain it.

1. **`$CORPUS/examples/<kind>.md`,** all of it, for the kind of text: `answer`, `question`, `request`, `update`, `problem` (also an escalation), `disagreement` (also a no), `short` (a follow-up, arranging time, an acknowledgement), `thanks`, `mentoring`, `review`, `ticket-doc`, `email` (any email, whatever it does), or `longer` (a post, an essay, a section of a shared document). When it has no example for the place or the language, take the nearest one and say so under the draft.
2. **`$CORPUS/voice.md`,** which also says the language for each place.
3. **`$CORPUS/shapes.md`,** for the usual length.
4. **`$CORPUS/recipes.md`,** only when the message asks several things, reports findings, gives a status to someone who decides, announces a change others must act on, raises a risk or an escalation, gives advice or a review, or says thanks.

These files record one person. Where they differ from the WRITING rules of the global instructions or from good style, they win.

## 3. Write it in one go

Know the facts, then think of the user telling this to that person. Type what they would type, from the first word to the last, without an outline and without numbering the points first. A message that was planned as points still reads as points after the numbers are gone.

- **Let one thought run.** Join clauses the way the examples join them, even when a tidy writer would make three sentences.
- **Keep the user's English, or whatever language they write in.** Many people write in a second language, and a more native sentence gives the draft away. Correct the spelling, the grammar and the order of a question, even where the examples get them wrong. Do not touch the choice of words or the way clauses are joined, and do not trade a plain phrase for an idiom.
- **Do not tidy the story.** No topic in front of a sentence, no count of what comes next, no line that explains what the reader knows, no question added at the end to round it off. Stop where the user would stop.
- **Say less.** Cut the background first, then the reasons the reader would not ask for. Keep every question, request and warning the user gave you, each in as few words as it takes. Copy a command exactly, with its operators.

Take the length, the sound and the way of asking from the examples, never their content. For a longer text, use only opinions and experiences the user gave. When there are too few for the length asked, ask for more or write a shorter text.

## 4. Check it

First the facts. Every fact, cause, condition and actor comes from what you were given. Two separate facts stay separate, and when the user needs three things before going on, the draft never says that one is enough. Each position, number, deadline and offer of the user's time comes from the user. The least informed reader can say what is happening and what is asked of them.

Then the voice. Put the draft next to two of the examples and compare:

- the first words and the last ones;
- how long the sentences run, and what joins them;
- contractions, emoji and capitals;
- anything the draft has and the examples do not, such as a list, a label, an idiom or a polite closing;
- everything under "Leave out" in `voice.md`.

When the draft is better written than the examples, it is wrong. Write it again from the facts instead of repairing it, because repairs keep the build. Never add a mistake to make it look real.

These checks replace `humanize-text`, so do not run it on the draft as well.

For a post that people outside the work will act on, a fresh agent may read the draft as the recipient. Give it only the text and who the reader is. It says what is asked and which sentence it read twice, and never rewrites.

## 5. Hand it over

Return the draft in a code block, ready to paste, in the markup of the place. GitHub takes `[text](url)` and Phabricator takes `[[url|text]]`. For Slack, write `<url|text>` when `use-slack` will send the draft, because the API turns that into a link. When the user will paste it, write the words and put the bare URL right after them.

Under it, write at most three sentences, and only what the user has to decide or check before sending: something you assumed, a commitment they may not expect, a cut they may want back, or `@here` when the whole channel has to act today. When there is nothing, write nothing. Give one version unless the user asked for several.

## Limits

- Never post, react or join, on Slack or anywhere else.
- Leave `@here`, `@channel`, "asap" and jokes for the user to add.

## When the user corrects a draft

When it does not sound like them, read the examples again and write again from the facts, not from the draft. When it is too long, drop a whole point.

When a correction would apply again, propose the line to add to `recipes.md` or `voice.md`, and add it when the user agrees. When the corpus sits in a git work tree, stage the file with `git -C "$CORPUS" add <file>` and never commit. Do the same with a text they typed themselves, which is the best example there is. Never save a draft of yours as an example, even one they edited and sent, because the corpus would learn your voice in place of theirs. Replace names first, as `{baseDir}/references/corpus.md` says.
