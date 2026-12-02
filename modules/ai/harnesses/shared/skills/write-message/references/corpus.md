# The corpus

What `write-message` reads from the directory named by its `corpus` setting. The skill ships no voice of its own. These files are the user's, and they belong in a private place because they hold the user's own messages.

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
    └── ticket-doc.md
```

Only `voice.md` is required. The skill goes on without any other file and says so under the draft. Nothing builds the corpus yet: the user writes these files, or an agent drafts them from messages the user exports.

## voice.md

How the user writes, as habits a draft can follow, for each language they write in:

- how a message starts and ends: casing, final punctuation, greetings, emoji;
- how requests, positions and reactions are phrased, with the phrases the user really uses;
- which language goes where (the team channel, other teams, reviews, tickets), when the user writes in more than one;
- a section titled "Leave out": the words and patterns the user never writes. Step 4 of the skill checks the draft against it.

State each habit as a default and name its exception. A correct sentence is never wrong because it breaks one.

## shapes.md

- the default length for each place (channel post, thread reply, DM, review comment, ticket note) in each language, as a typical size and a ceiling;
- when a message gets paragraphs or a list;
- for each kind of message (answer, question, request, update, problem, disagreement, follow-up, acknowledgement): what it contains and how it ends.

Measured numbers beat impressions. Say what they were measured on, and mark the thin ones as loose.

## recipes.md

One section for each kind of composed message: a reply to a stakeholder, an escalation, a review, thanks. Each holds the rules for it and a "Why" line with the correction that produced them. The skill proposes new lines here when the user corrects a draft.

## examples/

One file for each kind of message, named as in the table in step 3 of `SKILL.md`. An example is a message the user really sent, in a code block, under a line naming its place and language:

```
thread reply, English, 7 words
```

- Replace names, channels and links (`@person`, `#channel`, `<link|text>`), and anything else that should not leave the place it was written in.
- Keep the user's wording. Fix the typos, since a draft should not carry them.
- Cover each place and each language the user writes in. A handful in each file is enough.
- Never write an example for the user: an invented message teaches an invented voice.
