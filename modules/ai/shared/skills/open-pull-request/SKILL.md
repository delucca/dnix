---
name: open-pull-request
description: Creates or updates a GitHub pull request, or rewrites its title and description so a newcomer understands them, with no AI attribution. Use for open a PR or fix a PR description. NOT for landing on main (merge-and-cleanup).
argument-hint: "[optional title]"
allowed-tools: Bash(git *), Bash(gh *), Bash(cat *), Bash(ls *), Bash(command *), Bash(wc *), Read, Grep, Glob, Skill, Write
---

# PR (write and open pull requests)

## When NOT to use this skill

- **Landing work directly on main** (rebase, fast-forward, branch/worktree cleanup) instead of opening a review — use `merge-and-cleanup` instead.
- **Phabricator diffs** — use the repo's diff tooling instead; this skill is GitHub-specific (`gh pr create`).

## Goal

1. Open or update a GitHub pull request for the current branch.
2. Write a title and body that a reviewer who has never seen the work understands on the first read, with no marketing tone and no padding.
3. Never include any AI attribution, trailer, or metadata.
4. Respect existing repo conventions (PR templates, base branch, label style).

## Only the text

When the user asked only to write or rewrite a title or a description, read the diff and the pull request, follow section 5 and return the text. Do not commit, push, create or edit anything until they ask for it.

When they asked to change the title or description of a pull request that is already open, change only that: draft it with section 5, write the body to a file as section 6 shows, and run `gh pr edit`. Skip sections 1 and 2, because a push would publish commits they did not mention.

## Pre-flight

Run these in parallel:

- `git status --porcelain=v1`
- `git branch --show-current`
- `gh repo view --json defaultBranchRef -q .defaultBranchRef.name` (base branch; fall back to `main` if this fails)
- `git log --oneline <base>..HEAD` (commits on this branch)
- `git diff <base>...HEAD --stat` (diff shape)
- `git diff <base>...HEAD` (actual changes, for drafting the body)
- `gh pr view --json number,title,body,state,url 2>/dev/null` (does a PR already exist?)
- `ls .github/pull_request_template.md .github/PULL_REQUEST_TEMPLATE.md .github/PULL_REQUEST_TEMPLATE/ 2>/dev/null`
- `command -v gh >/dev/null 2>&1` (is gh installed)

Stop and ask if any of these are true:

- Current branch equals the base branch. A PR from `main` into `main` is nonsense.
- Zero commits ahead of the base. Nothing to PR.
- `gh` is not installed or not authenticated. Tell the user to run `gh auth login`.

## 1. Handle uncommitted changes

If `git status --porcelain=v1` has output:

1. Show the user what is uncommitted.
2. Ask: "There are uncommitted changes. Commit them first (via the commit-changes skill) and include in the PR, or leave them out?"
3. If the user says include, invoke the `commit-changes` skill, then continue.
4. If the user says leave out, continue with only what is already committed.

Never stash. Never `git add -A` without explicit approval from the user.

## 2. Push the branch

If the current branch has no upstream, or is ahead of its upstream:

```bash
git push -u origin HEAD
```

If push fails, stop and report the error. Do not retry with force.

## 3. Existing PR?

If `gh pr view` returned a PR for this branch:

1. Report the existing PR number, title, and URL.
2. Ask: "PR already exists. Update the title and body to match the current state, just re-sync by pushing new commits, or leave it alone?"
3. If the user wants to update body or title, draft new content per section 5, then run one or both of:
   ```bash
   gh pr edit <N> --title "<new title>"
   gh pr edit <N> --body-file /tmp/pr-body.md
   ```
4. If the user only wants to push new commits, you already did that in step 2. Stop.

Otherwise proceed to section 4.

## 4. Size check

Count added plus deleted lines from `git diff <base>...HEAD --stat` (the last line includes a total).

- Under ~400 lines: proceed.
- 400 to 1000 lines: warn the user. "This PR is about N lines. Large PRs get sloppier reviews. Proceed, or split it first?"
- Over 1000 lines: stop and ask. "This PR is about N lines. That is too large for a careful review. Split into smaller PRs, or proceed anyway?"

Soft warning, not a block. The user may have a reason.

## 5. Write the title and body

### Title rules

1. Imperative mood. "Add OAuth flow", not "Added OAuth flow" or "Adds OAuth flow".
2. Aim for 50 characters, hard cap 72. PR titles often become squash-merge commit subjects.
3. No trailing period.
4. No emoji. No decorative prefix.
5. If the repo uses Conventional Commits (check recent `git log --oneline`), match that format: `type(scope): description`.
6. If `$ARGUMENTS` was provided, use it verbatim as the title.
7. Otherwise derive the title from the commits and diff. Prefer intent over file names.

### Body structure

**If the repo has a PR template** (`.github/pull_request_template.md` or similar), use it as the skeleton. Fill in every section. If a section does not apply, write `n/a` or a one-line note. Do not delete sections. Do not add unrequested sections.

**Otherwise**, use this minimal template:

```markdown
## Why

<One to three sentences. The purpose or the problem, and what this change asks of the code or of the person who uses it, in words a newcomer understands.>

## <The main topic in one to three plain words, such as "The task", "The new limit" or "What changed">

<Short paragraphs of one to three sentences, in the order things happen. Say what there was before, with its number, and then what is different now.>

- <Only for parallel things, such as two ways to do it or three separate changes, each a full sentence.>

## <A second topic, only when there is one, such as "Grading", "Rollout" or "Migration">

<The same shape.>

## How to test

<Only checks you ran, with what they showed, or a step the reviewer has to do by hand. Delete the section when there is neither.>

## Notes

<Only if there is something non-obvious: a tradeoff, a limitation, a rollback concern, a follow-up. Delete the section entirely if there is nothing to say.>
```

A small change needs no more than "Why" and "What changed", and a one-line fix needs one sentence and no headings.

**Issue linking:** if the user provided an issue number, or one is obvious from the branch name (`fix/issue-123-...`), add `Closes #N` on its own line at the very bottom of the body. Nothing more.

### Writing style

Read `~/.config/ai/common/references/writing.md` first. The reader is a reviewer who has never seen this work.

- **Give each topic its own heading.** A reviewer looks for the part they need, and three topics under "What changed" become one dense block.
- **Keep paragraphs short,** with one to three sentences and one point each. Split a paragraph that explains the start, the task and the limits together.
- **Use a short list where things are parallel,** such as two options, three checks or separate changes. Keep the reasoning between points in sentences.
- **Explain a tradeoff in a paragraph of its own,** because that is what a newcomer cannot see in the diff.
- Give a real number from the change when the idea is hard to picture.
- Leave out what the diff or another file in it already shows, and name the file that holds the detail.
- Most descriptions fit in 100 to 250 words. When one runs longer, drop a point. Do not pack the same points into fewer sentences.
- Claim only what the diff or a test run shows, and say what you did not check.
- Use plain ASCII and no emoji.

Good:

```markdown
## Why

A single bad row stopped the whole import, and the user had to find that row by hand. This change lets an import finish and tells the user which rows failed.

## What changed

The importer used to read the file in one transaction, so one date it could not parse undid 4,000 good rows. It now saves the rows in groups of 500.

A row can fail in two ways, and both end up in the report:

- The value cannot be parsed, such as a date in the wrong format.
- The database refuses it, such as a repeated invoice number.

Smaller groups would lose fewer rows after a crash, but each one adds a commit. With 500, the import takes about as long as before.

## Notes

I did not test files over 1 GB.
```

## 6. Create the PR

Write the body to a tempfile using a quoted heredoc so nothing expands:

```bash
cat > /tmp/pr-body.md <<'PR_BODY_EOF'
<body text here, already passed through the style rules>
PR_BODY_EOF
```

Then create the PR:

```bash
gh pr create --title "<title>" --body-file /tmp/pr-body.md --base <base>
```

Add `--draft` only if the user explicitly asked for a draft.

After creation, report the PR URL from `gh pr create` output. Nothing else. No congratulations, no next-steps list.

## AI attribution: BANNED

Under no circumstance include any of these in the title, body, commits, or anywhere else touched by this skill:

- `Co-Authored-By:` for any AI, model, tool, or assistant.
- `Assisted-By:`, `AI-Assistant:`, `Generated-By:`, or any custom AI trailer.
- Phrases like "Generated with", "Written with help from", "Powered by", "With assistance from", or any other reference to an AI having been involved.
- Any tool name, model name, or assistant name as author, co-author, or contributor.

The human who opens the PR is the sole author. No exceptions.

## Hard prohibitions

Never, as part of this skill:

- `git push --force`, `git push -f`, `git push --force-with-lease` unless the user explicitly asks.
- `git rebase`, `git reset --hard`, `git commit --amend` (not part of opening a PR).
- `git stash` (touches unrelated work).
- `git restore`, `git checkout -- ...`, `git clean`.
- Invent test results, claim things were verified when they were not, or describe behavior you did not observe.
- Any AI attribution of any form (see section above).
- Unicode punctuation in any output (em dash, en dash, smart quotes, ellipsis, decorative symbols, emoji).
- Padding the body to look thorough. Blank sections get deleted, not filled with filler.
- Mixing unrelated concerns into the same PR. If the branch has two unrelated changes, warn the user and offer to split.

## Error cases

| Situation | Action |
|-----------|--------|
| On the base branch (main/master) | Stop. Ask the user to create a feature branch first. |
| Zero commits ahead of base | Stop. Report that there is nothing to PR. |
| `gh` not installed or not authenticated | Stop. Tell the user to install or run `gh auth login`. |
| `git push` fails | Stop. Report the error. Never force-push. |
| PR already exists for this branch | Report and ask whether to update or leave alone. |
| Diff over 1000 lines | Warn and ask whether to proceed or split first. |
| Repo has a PR template | Fill the template. Do not replace or delete its sections. |
| Uncommitted changes present | Ask before committing. Delegate to the `commit-changes` skill. |
