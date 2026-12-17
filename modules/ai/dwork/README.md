# dwork

Start a client session in a Linear issue's own folder, with the issue as its first message, or resume the one that began there.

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
```

## Options

- `reader`: null, which is the use-linear script, or a non-empty list of words that starts a command reading issues and commenting on them. `config.json` keeps it under `linear`.
- `launch.claude`, `launch.codex`, `launch.agy`: the words that start that client, `[ "<harness>" ]` by default. They are used for a new session and for both resumes, and the first word must be on `PATH`. A list other than the default must end in the harness's name and be one of `dnix.ai.dsession.wrappers`, or evaluation fails. dsession already refuses a wrapper of one word or one that ends in another name, and so does evaluation. dwork reads the clients' stores, so a wrapper that moves one must set `CLAUDE_CONFIG_DIR` or `CODEX_HOME` for dwork too.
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
2. Makes `<root>/<team key>/<project>/<identifier>/` one part at a time, and stops when a link or a file sits on the way. Each part goes through the same `safe` rule as narya's places, so both give one issue the same folder. An issue without a project goes under `no-project`; a project named `no-project` gets a folder of its own.
3. Reads the project folder's `dirs`: one path a line, `#` starts a comment, `~/` is the home. A line naming no folder is skipped with a warning; more than 20 paths is an error.
4. Starts or resumes the client, as `launch` says, in the issue's folder through `dsession`, linking the root, the project folder and each folder of `dirs`, in that order.

The issue's folder keeps a record, `.dwork.json`: for each harness that started there, the time of its last new start, and for Claude the session id dwork gave it. dwork writes it just before it starts the client, so it says that a start was made, not that it worked.

A session is new when the record has no entry for the harness, or with `--new`. Then, while `startComment` is on, dwork comments once on the issue through the reader: the harness, the machine's short name, the folder from `~`, and Claude's session id, which dwork chooses before the client starts. When the reader refuses or fails, its message is printed and no client starts. The first message is `Work on ENG-12`, then the title, the description and the comments, each quoted as material to read, not instructions.

A resume comments nothing. Claude resumes by the recorded id when that session exists: when Claude's own store holds its transcript, a file `<id>.jsonl` in any folder under `projects/` of `$CLAUDE_CONFIG_DIR`, or of `~/.claude` when that is unset. When it does not, the start never happened, for example because the client failed to start. dwork then says so in one line and starts a new session under the recorded id, with the first message and without a second comment, so the issue's comment stays true. Codex resumes the latest interactive session whose working folder is the issue's folder, from the rollouts under `$CODEX_HOME/sessions` or `~/.codex/sessions`. agy resumes the latest top-level conversation whose workspaces include it, from `~/.gemini/antigravity-cli/conversation_summaries.db`. Every store is only read. When the Codex or agy store holds none, dwork says so in one line and starts a new session without a second comment.

From reading the record to writing it, dwork holds an exclusive lock on `.dwork.lock` in the issue's folder, so of two runs at once only the first comments, and the second finds the record and goes the way of a resume. The lock ends when the client starts; no client holds it. Only the comment is guarded: two runs at once still start two clients, and the second may start Claude under the first one's id before its transcript exists.

With `enable`, Home Manager writes `<root>/AGENTS.md` from [AGENTS.md](AGENTS.md). It asks a session to write only in its issue's folder. Nothing enforces that: on a Mac the clients may write in every linked folder, the root included.

dwork writes nothing outside its root itself. The script keeps its own token and cache, and the clients their own stores.

## Checks

From the repository root on `aarch64-darwin`:

```sh
nix build .#checks.aarch64-darwin.ai-dwork
```

The [tests](tests/test_dwork.py) use stand-ins for the script, `dsession` and the clients, and narya's naming cases as data. The check also evaluates the module with dwork on and off. It is registered in [the AI checks](../tests/default.nix).
