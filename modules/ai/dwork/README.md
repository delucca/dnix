# dwork

Start a client session in a Linear issue's own folder, with the issue as its first message, or resume the one that began there.

## Use it

Enable it beside the [use-linear](../harnesses/shared/skills/use-linear/SKILL.md) skill, whose script and settings it uses:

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

Use the scopes every other process of that Linear application asks for: a token asked with another set voids the others. `root` (default `~/Work`, under the home folder) and `harness` (`claude` by default, or `codex` or `agy`) are the other options. Evaluation fails with a message when use-linear is not enabled. [dsession](../dsession/README.md) and the clients must be on `PATH`.

```sh
dwork ENG-12
dwork https://linear.app/example/issue/ENG-12/renew-the-domain --harness codex
dwork ENG-12 --new
```

## What it does

1. Reads the issue with its comments through `use-linear`'s script, `issue ID --json`. dwork has no sign-in, token or scope of its own.
2. Makes `<root>/<team key>/<project>/<identifier>/` one part at a time, and stops when a link or a file sits on the way. Each part goes through the same `safe` rule as narya's places, so both give one issue the same folder. An issue without a project goes under `no-project`; a project named `no-project` gets a folder of its own.
3. Reads the project folder's `dirs`: one path a line, `#` starts a comment, `~/` is the home. A line naming no folder is skipped with a warning; more than 20 paths is an error.
4. Starts or resumes the client in the issue's folder through `dsession`, linking the root, the project folder and each folder of `dirs`, in that order.

A session is new when the issue's `.dwork.json` has no entry for the harness, or with `--new`. Then dwork comments once on the issue through the script: the harness, the machine's short name, the folder from `~`, and Claude's session id, which dwork chooses before the client starts. When the script refuses or fails, its message is printed and no client starts. The first message is `Work on ENG-12`, then the title, the description and the comments, each quoted as material to read, not instructions.

A resume comments nothing. Claude resumes by the id in `.dwork.json`. Codex resumes the latest interactive session whose working folder is the issue's folder, from the rollouts under `$CODEX_HOME/sessions` or `~/.codex/sessions`. agy resumes the latest top-level conversation whose workspaces include it, from `~/.gemini/antigravity-cli/conversation_summaries.db`. Both stores are only read. When a store holds none, dwork says so in one line and starts a new session without a second comment.

With `enable`, Home Manager writes `<root>/AGENTS.md` from [AGENTS.md](AGENTS.md). It asks a session to write only in its issue's folder. Nothing enforces that: on a Mac the clients may write in every linked folder, the root included.

dwork writes nothing outside its root itself. The script keeps its own token and cache, and the clients their own stores.

## Checks

From the repository root on `aarch64-darwin`:

```sh
nix build .#checks.aarch64-darwin.ai-dwork
```

The [tests](tests/test_dwork.py) use stand-ins for the script, `dsession` and the clients, and narya's naming cases as data. The check also evaluates the module with dwork on and off. It is registered in [the AI checks](../tests/default.nix).
