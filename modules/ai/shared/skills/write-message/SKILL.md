---
name: write-message
description: Drafts a message to a person (Slack, review, ticket or doc comment) in the user's voice, sized by place and reader. Never posts. Use for draft a reply, write a slack message. NOT for longer text (write-in-voice).
argument-hint: "[what to say, where it goes, who reads it]"
allowed-tools: Read, Edit, Bash(git *)
---

# write-message

Writes one message for the user to send to a person: a Slack DM, thread reply or channel post, a code review comment, a ticket or doc comment. The message takes its length and shape from where it goes and who reads it, and its wording from how the user writes. The result is a draft for the user to send. This skill never posts.

Other skills use it for any text that goes out under the user's name to a person: give it the situation and the facts from step 1, take back the draft from step 5. When a question comes up and nobody can answer it, the question is the output, not a draft built on a guess.

## When not to use

- PR and diff descriptions, ticket bodies, documents: `open-pull-request`, `write-ticket`.
- A post, an essay or other longer text in the user's voice: `write-in-voice`.
- Cleaning text that is not a message to a person: `humanize-text`.
- Sending. The user posts their own messages.

## The corpus

How the user writes lives outside the skill, in a corpus directory the user owns. Read `~/.config/ai/settings/write-message.json` first: its `corpus` field is that directory's absolute path, written `$CORPUS` below. If the file or the field is missing, stop and tell the user to set `dnix.ai.skills.write-message.settings.corpus`.

| File | Holds |
|---|---|
| `$CORPUS/voice.md` | How the user writes: casing, greetings, phrases, which language goes where, and a "Leave out" list |
| `$CORPUS/shapes.md` | The default length for each place, and what each kind of message contains and how it ends |
| `$CORPUS/recipes.md` | Rules for messages that take composing, each from a correction the user gave |
| `$CORPUS/examples/<kind>.md` | Messages of one kind that the user really sent, with names replaced |

Without `voice.md` there is no voice to write in: stop and point the user at `references/corpus.md`, which says what each file must hold. When any other file is missing, go on without it and say so under the draft.

## 1. Settle the situation

Get these from `$ARGUMENTS`, the calling skill, the conversation, or the thread being answered. Ask only for what cannot be read or inferred, in one question.

| Needed | Because |
|---|---|
| Where it goes: DM, thread reply, channel post, group DM, review comment (inline, summary, or a reply on the user's own change), ticket comment, doc comment | It sets the default length and shape |
| Who reads it, counting people cc'd and anyone it may be forwarded to | The less context they share, the more the message has to carry |
| What it does: answer, question, request, update, problem, disagreement, follow-up, thanks, acknowledgement. Often two of these, such as an answer and then a request | It sets what goes in and how it ends |
| What the reader should do next, and by when | A message without its ask gets questions back |
| The facts, and the position the user takes | The skill writes the words. The substance is the user's |

Then:

- Read what the message answers (the thread, the PR, the ticket) before writing. For advice on someone's work, read the work itself in depth, and say what was read and what was only skimmed: advice from a quick read is advice the user has to take back. When only a description of the work is available, write from it and say under the draft that the work itself was not read.
- A rough draft of the user's own counts as the facts and the position. Keep their wording where it already fits.
- Pick the language from the place, by the rule in `$CORPUS/voice.md`. When the place does not settle it, ask before a long message; for a short one, choose and name the language under the draft.
- When the position is missing or unclear (approve or block, yes or no, which option), ask. Never fill it in.

## 2. Pick the shape

Read `$CORPUS/shapes.md`: it gives the default length for each place, and what each kind of message contains and how it ends. In every place:

- One line is the default when there is little to say. That covers most replies.
- Add paragraphs or a list when the reader needs several separate things: options to choose from, points to confirm, steps. A word count alone never calls for structure.
- No Markdown headings in a message.
- A reply in a live exchange says its one thing. A post that opens a topic carries its own context.

Read `$CORPUS/recipes.md` only when the message carries composed content: an investigation to report, several actions for the reader, an escalation, advice on someone's work, a review, or thanks and praise. A simple question, answer or request keeps the default for its place, whoever reads it.

## 3. Write it the way the user writes

1. Read `$CORPUS/voice.md`.
2. Read the examples file for what the message does:

   | The message is | Read |
   |---|---|
   | An answer | `$CORPUS/examples/answer.md` |
   | A question | `$CORPUS/examples/question.md` |
   | A request | `$CORPUS/examples/request.md` |
   | An update | `$CORPUS/examples/update.md` |
   | A problem or an escalation | `$CORPUS/examples/problem.md` |
   | A disagreement or a no | `$CORPUS/examples/disagreement.md` |
   | A follow-up, arranging time, an acknowledgement | `$CORPUS/examples/short.md` |
   | Thanks or praise | `$CORPUS/examples/thanks.md` |
   | A DM to someone the user mentors | `$CORPUS/examples/mentoring.md` |
   | A review comment, or a reply on the user's own change | `$CORPUS/examples/review.md` |
   | A ticket or doc comment | `$CORPUS/examples/ticket-doc.md` |

   When that file is missing, or has no example for the place or the language, take the shape from the nearest example and the wording from `$CORPUS/voice.md`, and say so under the draft.
3. Write from the facts, directly in that voice, instead of writing a formal version and loosening it afterwards, which leaves the formal structure in place.
4. Write as the user would type it to that person: first person, the reason attached to the claim.

## 4. Check it

| Check | Question to answer |
|---|---|
| Reader | Read as the least informed reader named in step 1, can they say what is happening and what is asked of them? For an escalation, can a manager repeat it to a director in one sentence? |
| Size | Is it within the default for the place, or the ceiling of its recipe? Ranges are ceilings: never pad up to one. Leave out detail the reader does not act on, and name under the draft what was left out |
| Substance | Is every position, number, deadline and offer of the user's time something the user gave? |
| Voice | Is it free of everything under "Leave out" in `$CORPUS/voice.md`? |
| Template | A greeting line, then numbered asks, then a closing offer is a template. Does it read as a person talking instead? |

Do not run `humanize-text` on the draft. That skill rewrites by general rules, and some of them undo habits the corpus records. `$CORPUS/voice.md` already carries the tells that matter for a message.

For a high-stakes post, another model may read the draft as the recipient and report what it is being asked to do and which sentence it read twice. It reports and never rewrites the draft.

## 5. Hand it over

Return the message in a code block, ready to paste, in the markup of the place:

- GitHub: Markdown, `[text](url)`.
- Phabricator: Remarkup, `[[url|text]]`.
- Slack: `<url|text>` renders only when the text goes through the API, for example a draft sent to the user's own DM at their request. In a draft pasted by hand, write the words and put the bare URL right after them.

Under the draft, only what the user needs in order to decide:

- what the text commits them to (a decision, a date, an offer of their time);
- anything assumed, marked as assumed, and anything left out;
- the language, when it was a choice;
- that `@here` may be warranted, when everyone in the channel has to act today.

One message, unless the user asked for several. No commentary on the draft and no alternatives unless asked.

## Limits

- The draft is the output. Never post, react or join, on Slack or anywhere else.
- The substance comes from the user. Ask for a missing position, opinion, number or example.
- Write standard spelling and grammar, whatever the examples show. A message typed fast carries slips; a draft does not.
- `@here`, `@channel`, "asap" and jokes are the user's to add. Keep them out of the draft even when the whole channel must act; say so under it instead.
- The examples show form. Never reuse their content.

## When it goes wrong

| Symptom | Fix |
|---|---|
| The draft reads generic | The examples file was not read, or it was for another kind of message. Read the matching one and write again from the facts |
| The reader cannot tell what is asked | The ask is missing or buried. Put it in the first paragraph, in one sentence |
| The user says "too long" | Cut what the reader does not act on |
| The user says "mechanical" or "looks like AI" | Remove the template (step 4), vary the sentences, put the reasons back as plain clauses |
| A recipe made a simple message heavy | The recipe did not apply. Go back to the default for the place |

When the user corrects a draft in a way that would apply again, propose the line to add to `$CORPUS/recipes.md` or `$CORPUS/voice.md`, and add it when they agree. When the corpus sits in a git work tree (`git -C "$CORPUS" rev-parse --show-toplevel` succeeds), stage the file with `git -C "$CORPUS" add <file>`. Never commit. The user prunes and extends the examples themselves.
