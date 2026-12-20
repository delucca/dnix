# dwork

Start a client session in a Linear issue's own folder, with the issue as its first message, or resume the one that began there.

- [Use it](#use-it)
- [Options](#options)
- [What a reader provides](#what-a-reader-provides)
- [What it does](#what-it-does)
- [After a rename or a move in Linear](#after-a-rename-or-a-move-in-linear)
- [Checks](#checks)

## Use it

Enable it beside the [use-linear](../harnesses/shared/skills/use-linear/SKILL.md) skill, whose script and settings it uses, or set `reader` to another command (see [What a reader provides](#what-a-reader-provides)):

```nix
dnix.ai = {
  enable = true;
  skills.use-linear = {
    enable = true;
    settings.scopes = [ "read" "write" ];
  };
  dwork.enable = true;
};
```

Use the scopes every other process of that Linear application asks for: a token asked with another set voids the others. `root` (default `~/Work`, under the home folder) and `harness` (`claude` by default, or `codex` or `agy`) are the other options. Evaluation fails with a message when neither use-linear is enabled nor `reader` is set, and when `dnix.ai.dsession` is off, because dwork starts every client through dsession. [dsession](../dsession/README.md) and the clients must be on `PATH`.

```sh
dwork ENG-12
dwork https://linear.app/example/issue/ENG-12/renew-the-domain --harness codex
dwork ENG-12 --new
dwork ENG-12 --where
```

`--where` reads the issue, prints its folder from `~` and exits 0. It makes, posts and starts nothing, and needs neither `dsession` nor the client on `PATH`.

## Options

- `reader`: null, which is the use-linear script, or a non-empty list of words that starts a command reading issues and commenting on them. `config.json` keeps it under `linear`.
- `launch.claude`, `launch.codex`, `launch.agy`: the words that start that client, `[ "<harness>" ]` by default. They are used for a new session and for both resumes, and the first word must be on `PATH`. A list other than the default must end in the harness's name and be one of `dnix.ai.dsession.wrappers`, or evaluation fails. A wrapper of one word, or one that ends in another name, fails evaluation too: dsession would ignore its whole config file because of it. dwork reads the clients' stores, so a wrapper that moves one must set `CLAUDE_CONFIG_DIR` or `CODEX_HOME` for dwork too.
- `cwd`: null, or a folder under the home, typed like `root`. Set, every session starts there instead of in its issue's folder, which Claude's memory and resume key on. It must exist; dwork checks it before it reads the issue. agy is refused with it: evaluation fails when it is the default harness, and `--harness agy` exits 1.
- `issuesUnder`: one folder name, `[A-Za-z0-9_-]*`, empty by default. `work` puts the issue at `<project>/work/<issue>/`. The project folder stays where it was: `dirs` is read there and the project is the folder linked. With it set, dwork and narya, a separate agent runner that is not part of this repository and whose folder naming dwork must match, no longer give one issue the same folder; `cwd` alone does not change the folder.
- `instructions`: the file installed as `<root>/AGENTS.md`, the shipped [AGENTS.md](AGENTS.md) by default. dwork stays the only writer of that file. The shipped text sends a session to its own issue's folder, so evaluation fails when `cwd` or `issuesUnder` is set and `instructions` is not.
- `startComment`: true by default. Off, a new session makes no comment on the issue, and the lock and the record are kept as before. Turn it off when the reader signs as a person: the comment carries a host name and a local path.

## What a reader provides

`dwork` reaches the tracker through one command, `reader`, the way [organize-work](../harnesses/shared/skills/organize-work/references/tracker.md) reaches its tracker skill. This is the contract.

- `<reader> issue <ISSUE> --json`. dwork passes `<ISSUE>` as the person typed it. The least a reader accepts:
  - an identifier, `[A-Za-z][A-Za-z0-9]*-[0-9]+` in any case, which it upper-cases;
  - a link `https://linear.app/<workspace>/issue/<identifier>`, with any slug, query or fragment after it. It gives that identifier, upper-cased, after it checked that the workspace is its own, compared without regard to case;
  - a link to another workspace, and anything else, exits non-zero and says why.

  use-linear strips surrounding spaces and also takes an issue's UUID; a reader may take a UUID too.
- It prints one JSON object.
  - Required: `identifier`, `title` and `team.key`, all strings, and `comments.nodes`, a list.
  - Optional: `description`, a string or null; `project`, null or an object with a string `name`.
  - dwork ignores every other field. `id` and `project.id` are kept for identity tracking, which is deferred: a reader that has them may give them already.
  - `identifier` is the one the tracker holds now, which may differ from the one asked. dwork names the folder and the comment by it, and it must be one line that matches the pattern above.
- `comments.nodes` holds the latest comments by creation time, as many as the reader chooses, in any order. dwork sorts them by `createdAt` before it writes the message. Each comment has:
  - `createdAt`, an ISO 8601 time in UTC: dwork prints its first 16 characters and the word UTC;
  - `body`, a string;
  - its author as an object with a string `name` of one line, under one of `user`, `botActor` or `externalUser`. A reader over another source converts what it has: a person becomes `"user": {"name": "<display name>"}`, an integration goes under `botActor`, and an unknown author leaves all three out, which dwork prints as "someone".
- A long answer may go to a file named on the first line, as `# <label>: <n> bytes, saved to <path>`.
- `<reader> comment <IDENTIFIER> <BODY>` exits 0 when the comment was made. Its output is not read. It is required only while `startComment` is on.

dwork checks everything it will use before it makes a folder or posts anything. An answer that fails a check ends as "the reader's answer for ISSUE is not an issue": exit 1, nothing made, nothing posted.

## What it does

1. Reads the issue with its comments through the reader, `issue ID --json`. With use-linear, dwork has no sign-in, token or scope of its own.
2. Makes `<root>/<team key>/<project>/<identifier>/` one part at a time, and stops when a link or a file sits on the way. Each part goes through the same `safe` rule as the runner's places, so both give one issue the same folder while `issuesUnder` is empty. An issue without a project goes under `no-project`; a project named `no-project` gets a folder of its own.
3. Reads the project folder's `dirs`: one path a line, `#` starts a comment, `~/` is the home. A line naming no folder is skipped with a warning; more than 20 paths is an error.
4. Starts or resumes the client, as `launch` says, in the issue's folder through `dsession`, linking the root, the project folder and each folder of `dirs`, in that order.

The issue's folder keeps a record, `.dwork.json`: for each harness that started there, the time of its last new start (`began`), for Claude the session id dwork gave it, and for Codex with `cwd` set a `token` and, once found, the `session`. dwork writes it just before it starts the client, so it says that a start was made, not that it worked.

A session is new when the record has no entry for the harness, or with `--new`. Then, while `startComment` is on, dwork comments once on the issue through the reader: the harness, the machine's short name, the folder from `~`, and Claude's session id, which dwork chooses before the client starts. When the reader refuses or fails, its message is printed and no client starts. The first message is `Work on ENG-12` (with `cwd` set, see below), then the title, the description and the comments, each quoted as material to read, not instructions.

A resume comments nothing. With `cwd` set, Codex does not resume by its folder (see below). Claude resumes by the recorded id when that session exists: when Claude's own store holds its transcript, a file `<id>.jsonl` in any folder under `projects/` of `$CLAUDE_CONFIG_DIR`, or of `~/.claude` when that is unset. When it does not, the start never happened, for example because the client failed to start. dwork then says so in one line and starts a new session under the recorded id, with the first message and without a second comment, so the issue's comment stays true. With `cwd` unset, Codex resumes the latest interactive session whose working folder is the issue's folder, from the rollouts under `$CODEX_HOME/sessions` or `~/.codex/sessions`. agy resumes the latest top-level conversation whose workspaces include it, from `~/.gemini/antigravity-cli/conversation_summaries.db`. Every store is only read. When the Codex or agy store holds none, dwork says so in one line and starts a new session without a second comment.

From reading the record to writing it, dwork holds an exclusive lock on `.dwork.lock` in the issue's folder, so of two runs at once only the first comments, and the second finds the record and goes the way of a resume. The lock ends when the client starts; no client holds it. Only the comment is guarded: two runs at once still start two clients, and the second may start Claude under the first one's id before its transcript exists. Codex with `cwd` set is the exception, below.

With `enable`, Home Manager writes `<root>/AGENTS.md` from `instructions`, by default the shipped [AGENTS.md](AGENTS.md). That one asks a session to write only in its issue's folder. It also tells a session that began elsewhere to ask `--where` for the folder, which only prints it, and to make the folder itself when it is missing. Nothing enforces that: on a Mac the clients may write in every linked folder, the root included.

With `cwd` set, the first message names the project folder and the issue folder from `~`, after the header lines, because the session no longer starts in them. The issue folder is not linked, on purpose: Codex gets one overlay home per list of linked folders, and each overlay signs in once, and again after the temp folder is cleared. Linking the issue folder would make that once per issue instead of once per project. dwork creates the folders on the way to the issue folder, team, project, `issuesUnder` and issue, and keeps `.dwork.json` and `.dwork.lock` inside the issue folder. It leaves the project's `AGENTS.md` and `dirs` alone, which are the person's.

### Codex with `cwd`

With one folder for every issue, "the latest session of the folder" would resume another issue's session, so Codex is found by a token. A new start puts `Dwork-Token: <uuid>` on the first message's second line, and the entry in the record is `{began, token}`, with `session` added once found. To find the session, dwork reads Codex's rollouts as JSONL: a candidate starts with a `session_meta` whose `source` is `cli` and whose `cwd` is the configured one; in it, up to the first model output, a user message whose `input_text` begins with the two lines `Work on <ISSUE>` and `Dwork-Token: <uuid>` is the match. One match gives the id, which dwork writes into the entry as `session` and resumes, now and from then on while a rollout with that id is in the store. dwork never chooses between matches. Every other case exits 1 with nothing started and no comment, and `--new` is always the way out, as it starts under a new token:

- no match for the recorded token: the session is still opening, or never started. A second run made while the first is opening ends here, so two runs at once no longer start two clients;
- several matches, such as a fork or a copied first prompt: the line lists the ids;
- a recorded `session` whose rollout is gone;
- an entry from before tokens, with neither a token nor a session, such as one a Codex start wrote while `cwd` was unset;
- a store that cannot be read, with no `sessions` folder or a candidate that fails before its first prompt: the line names the path and the error.

A last line of a rollout that is cut off is taken as the end of the file.

dwork writes nothing outside its root itself. The script keeps its own token and cache, and the clients their own stores.

## After a rename or a move in Linear

A folder's name comes from the team key, the project's name and the identifier, so a project renamed in Linear, or an issue that changes project or team or gets its first project, has a new place. Without any step, the next plain run makes the new folder beside the old one, which stays as it was, comments again when `startComment` is on and starts a new session. To carry the old folder over instead:

1. Close the sessions of the issues concerned.
2. `dwork <ISSUE> --where` gives the new place.
3. Make the folder the move lands in: the team folder for a renamed project, the new project folder for an issue. If the folder you would move to already exists, stop and merge by hand, keeping the newer `.dwork.json`.
4. Move the project folder for a renamed project, or the issue folder for an issue that changed project or team or got its first project.
5. Check that the project folder now in use holds the right `AGENTS.md` and `dirs`.
6. Start with `dwork <ISSUE> --new`. The old session's first message, and the old comment when comments are on, name the old folder, and a resume does not replace what a conversation already holds ([dsession](../dsession/README.md)). With `cwd` unset, Codex is also found by its folder.

## Checks

From the repository root on `aarch64-darwin`:

```sh
nix build .#checks.aarch64-darwin.ai-dwork
```

The [tests](tests/test_dwork.py) use stand-ins for the script, `dsession` and the clients, and the runner's naming cases as data. The check also evaluates the module with dwork on and off. It is registered in [the AI checks](../tests/default.nix).
