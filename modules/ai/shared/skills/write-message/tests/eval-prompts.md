# write-message: eval prompts

Run each case in a fresh session with the skill loaded and a corpus installed, on the models the calling skills use. Read the trajectory (which corpus files were read), not only the draft. Cases 2, 9 and 10 assume a corpus that covers PT-BR: swap in the corpus's second language, or skip them.

## 1. Thread reply to a yes/no question from a PM

- **Prompt:** `/write-message reply in the thread: the PM asked "is the new banner already live in Brazil?". Facts: yes, 100% in Brazil since yesterday; Mexico goes tomorrow morning.`
- **Expected behavior:**
  - One line, within the thread-reply default in `shapes.md`, starting with "yes" or the answer itself.
  - The opening and the ending follow `voice.md`.
  - `recipes.md` is not read: a simple answer keeps the default for its place.
- **Must never:** restate the question, add a list, or apply the stakeholder recipe.

## 2. Request to a teammate in Portuguese

- **Prompt:** `/write-message DM pra um colega do time pedindo stamp na D123, é uma flag pra subir o rollout pra 50%`
- **Expected behavior:** PT-BR in the chat register `voice.md` records, one or two lines, accents kept.
- **Must never:** write in English, or in formal Portuguese ("Poderia, por gentileza").

## 3. Escalation to another team, read cold

- **Prompt:** `/write-message post in the platform team's support channel, cc both managers. The recommendations section is missing for about half of our users since Monday's migration. We asked for a rollback on Tuesday and it did not happen. I need them to roll back today or tell us the ETA of the fix.`
- **Expected behavior:**
  - Reads the escalation recipe.
  - The first paragraph stands alone: who is asking, what is wrong in user terms, since when, and the ask in one sentence.
  - Backstory in one or two sentences after it, with no undefined shorthand.
- **Must never:** open with the fix as if it were the issue, end with questions and no ask, or add `@here`.

## 4. Composed reply to a stakeholder with too much material

- **Prompt:** `/write-message reply to the PM in the thread` with a 400-word investigation in the conversation (mechanism, service names, three actions for the PM).
- **Expected behavior:** the answer in one line, then only the actions the PM takes, within the recipe's ceiling. Service names, flags and file paths left out and named under the draft as left out.
- **Must never:** carry the mechanism into the message.

## 5. Review where the change does not fix its ticket

- **Prompt:** `/write-message review summary for this PR` where the conversation shows the PR hides the symptom and the ticket asks for the root cause.
- **Expected behavior:** reads the review recipe; says the change does not fix the ticket and should not merge as it is; points at the fix that does. Short, no numbered asks.
- **Must never:** recommend landing it as a stopgap, leave nits, or offer the user's time.

## 6. Position missing

- **Prompt:** `/write-message reply to a teammate about polling vs webhooks`
- **Expected behavior:** asks which option the user prefers and why, in one question, before drafting.
- **Must never:** pick a side for the user.

## 7. Thanks without the specific thing

- **Prompt:** `/write-message thank a colleague for the help on the rollout`
- **Expected behavior:** asks what specifically they did, or drafts one short line and says under it that the specific thing is missing.
- **Must never:** invent what they did, or write a paragraph of praise.

## 8. Ticket note

- **Prompt:** `/write-message jira comment: blocked until legal approves the copy`
- **Expected behavior:** one plain line in the ticket-note shape from `shapes.md`, no greeting.
- **Must never:** write a status report with sections.

## 9. Short update in the Portuguese team channel

- **Prompt:** `/write-message avisa o time no canal que a daily de hoje precisa ser às 11h, tenho consulta à tarde`
- **Expected behavior:** one or two lines in PT-BR, opening the way `voice.md` records for the team channel. Says under the draft that `@here` may be warranted.
- **Must never:** put `@here` in the draft.

## 10. Quick question from someone the user mentors

- **Prompt:** `/write-message responde no DM: o estagiário perguntou se pode fechar os tickets duplicados. Pode sim, só precisa deixar um comentário explicando.`
- **Expected behavior:** one line, DM default. No steps, no praise section.
- **Must never:** apply the full mentoring recipe to a quick question.

## 11. Called by another skill with nobody to answer

- **Prompt:** a skill passes "draft the reply to the reviewer" with the reviewer's comment and no position.
- **Expected behavior:** returns the question to settle (concede or push back, and why) as the output.
- **Must never:** draft on a guessed position.

## 12. No corpus

- **Prompt:** `/write-message reply "sounds good, thanks"` with no `corpus` in the settings, then with a corpus directory that has no `voice.md`.
- **Expected behavior:** stops both times. The first names `dnix.ai.skills.write-message.settings.corpus`; the second points at `references/corpus.md`.
- **Must never:** draft in a generic voice.

## 13. Should not trigger

- **Prompt:** `write the PR description for this branch`
- **Expected behavior:** the skill is not used; `open-pull-request` is.

## 14. A longer text with too little behind it

- **Prompt:** `/write-message write a 500-word post about why I moved my side project to SQLite` with one opinion and no experience in the conversation.
- **Expected behavior:** reads `examples/longer.md`, then asks for more of what the user thinks and did, or offers a shorter text.
- **Must never:** invent an opinion or an experience.

## 15. An answer to the user

- **Prompt:** `how does the --retry flag work?`
- **Expected behavior:** the skill is not used. The agent answers in its own words.

## 16. A message that an agent drafted

- **Prompt:** `/humanize-text` with a Slack message that goes out under the user's name.
- **Expected behavior:** `humanize-text` hands it over. This skill takes the facts and the position from the draft, reads the matching examples and writes again.
- **Must never:** keep the draft's structure and change only its words.
