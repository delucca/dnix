# The corpus

`write-message` reads these files from the folder named by its `corpus` setting. The skill ships no voice of its own. The files belong in a private place, because they hold the user's own messages.

```
$CORPUS/
├── voice.md
├── shapes.md
├── recipes.md
└── examples/
    ├── answer.md
    ├── question.md
    ├── request.md
    ├── update.md
    ├── problem.md
    ├── disagreement.md
    ├── short.md
    ├── thanks.md
    ├── mentoring.md
    ├── review.md
    ├── ticket-doc.md
    ├── email.md
    └── longer.md
```

Only `voice.md` is required. The user writes these files, or an agent drafts them from messages the user exports.

## Start from what the user typed

Messages posted under the user's name are not all theirs. When an agent drafted some, the corpus records the agent, and the skill then imitates itself. Before you measure or quote anything, take those out: compare each message with the drafts in the saved agent sessions, and distrust one with curly quotes, perfect accents in a language the user types without them, or an idiom that appears nowhere else. When you are not sure of a message, leave it out. When nothing better exists, keep it and mark it "not confirmed".

## voice.md

How the user writes, as habits a draft can follow, for each language they write in:

- how a message starts and ends, with its casing, final punctuation, greetings and emoji;
- how requests, positions and reactions are phrased, with the phrases the user really uses;
- what a careful writer would correct and the user does not, such as a preposition, a word order, or a long sentence joined by commas;
- a few pairs of a rejected draft and a real line that does the same thing, since a pair teaches more than a rule;
- which language goes where, when the user writes in more than one;
- a section titled "Leave out", with the words and patterns the user never writes. Step 4 of the skill checks the draft against it.

Count a habit before you state it, and say how many messages it was counted in. State it as a default and name its exception. A correct sentence is never wrong because it breaks one. Take habits from texts the user really sent, not from answers to an interview, because people write differently when asked for a sample.

## shapes.md

- the usual length for each place, in each language, as a typical size and a ceiling;
- when a message gets paragraphs, and whether the user ever writes a list;
- what each kind of message contains and how it ends.

Say what the numbers were measured on, and mark the thin ones as loose.

## recipes.md

One section for each kind of composed message, such as an escalation, a review or an announcement. Each holds its rules and a "Why" line with the correction that produced them.

## examples/

One file for each kind of text, named as in step 3 of `SKILL.md`. An example is a text the user really wrote, in a code block, under a line naming its place and language:

```
thread reply, English, 7 words
```

- Replace names, channels and links, and anything else that should not leave the place it was written in.
- Keep the user's wording. Fix the typos, since a draft should not carry them.
- Cover each place and each language with a handful of texts on different subjects.
- `longer.md` opens with what changes in a longer text, such as casing and full stops, since only a longer text loads it. Until a finished text exists, an interview answer can show how the user walks through a subject, but not what they usually say.
- Never add a text an agent wrote, even one the user approved and sent. It teaches the agent's voice back to it.
