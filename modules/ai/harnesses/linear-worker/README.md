# linear-worker

Keep the settings and the instructions of Linear's coding worker, the program that starts Claude Code and Codex from Linear's Workbench.

## Use it

```nix
dnix.ai = {
  enable = true;
  linearWorker = {
    enable = true;
    settings = {
      permissionMode = "auto";
      remoteTunnel = false;
    };
    instructions = ./linear-chats.md;
  };
};
```

The module sets no key of `settings` itself: the folders, the mode, the tunnel and the enabled agents are the consumer's. `instructions` is a file, as for [dwork](../../dwork/README.md), and is not written while it is null.

## What the switch does

- `instructions` is installed as `~/.linear/AGENTS.md`, which the worker adds to every session it starts.
- `settings` is merged into `~/.linear/local-coding-worker/config.json` on every switch, after the home files are linked. The worker rewrites that file and takes some keys only from it, so the module merges instead of owning it: objects merge key by key, and a declared list replaces the worker's list.
- The merge holds the worker's own lock, `config.json.lock` beside the file, from the read to the rename, with the `flock` nixpkgs ships. A change the worker or the app makes meanwhile is not overwritten.
- The merged file goes to the worker's own `settings get --config`, which prints `{configPath, exists, settings}` for a file it accepts. For a file it rejects it prints `{configPath, exists: true, settings, error}` when the schema fails and `{configPath, exists: true, error}`, with no `settings`, when the file is not JSON; the exit is 0 either way. The merge installs the file only when the worker prints exactly one document with those three keys for that file, `exists` true, `settings` an object and no other key. Anything else is a rejection: an empty, malformed, error or extra-key answer, more than one document, a failing exit, or no answer within 20 seconds. A rejection leaves the live file as it was and the switch prints a short reason and a warning. The worker updates itself, so a later build that adds a key to that document fails closed until the check is updated.
- The live file, the declared file and the worker's answer are checked as strict JSON before jq reads them, because jq accepts numbers like `01` and `NaN` that the worker's `JSON.parse` refuses. Each file must hold exactly one JSON object.
- The file ends up readable by its owner only, whether or not the merge changed it.
- Nothing is merged until the worker is installed, at `~/Applications/Linear Coding Worker.app/Contents/MacOS/linear-local-coding-worker` on macOS or `$XDG_DATA_HOME/linear-coding-worker/linear-local-coding-worker` on Linux (`~/.local/share` when `XDG_DATA_HOME` is unset, is not an absolute path or holds a line break; an absolute path is resolved as `path.resolve` does, `..` included). The Linux path comes from the worker's installer code and was not run.

## What stays with the app

The worker is installed from the Linear app, not by this module: turn Workbench on in Preferences, then link the device under Local agent settings. The worker updates itself, so a pinned copy would fight it.

Switch right after linking. The worker treats a missing `remoteTunnel` as on, so until a switch declares it, a linked device accepts remote devices a person pairs. Before the first chat, check that the answer of `linear-local-coding-worker settings get` says `"remoteTunnel":false`. Applying `false` disconnects the remote devices already paired. If it is not `false`, the merge failed: read the switch's warning.

A target the worker finds on the machine is enabled when it is first chosen. To run Claude Code alone, declare the others off, as `targets.codex.enabled`, `targets.opencode.enabled` and `targets.antigravity.enabled` set to `false`. The merge keeps what it is not given: custom ACP targets, aliases that extend a built-in and a `claude.enabled = false` already in the file stay, so Claude alone holds only when none is set by hand. `settings get` shows the configured overrides, not the effective agent list.

The module links no skill under `~/.linear` or `~/.agents`: the worker starts the clients, which load the skills they already have.

`skipPermissions` does not reach the worker; set its mode in `settings`. `protectLogin` allows only managed MCP servers, which refuses the two servers the worker gives every session, so the two do not go together yet; a switch with both on warns.

There is no key for folders the worker may not read: its own list of unreadable paths holds only its files. Keep client material out of a chat with the text in `instructions`.

## Checks

```sh
nix build .#checks.aarch64-darwin.ai-linear-worker
```

The check holds the module cases and [the merge script's cases](tests/merge-settings-test.sh), run against a stand-in worker.

### That a chat loads the skills

After the device is linked, the switch is made and the worker is restarted, so that no Claude process warmed before the switch is reused. Every Claude Code transcript records the mode, the working folder, the instruction files and the skill list, so the proof reads the transcript of a chat.

```sh
W="$HOME/Applications/Linear Coding Worker.app/Contents/MacOS/linear-local-coding-worker"
"$W" status
"$W" settings get
ls ~/.linear/skills ~/.agents/skills
```

The status says `running: true`, the settings are the declared ones with no `error`, and both `ls` fail, so any skill seen later comes from Claude's own folders.

Start a chat in a declared folder with Claude Code and give it a first message that no other session has, such as a line with a random word, to find its transcript by. `<folder>` is the chat's folder with every `/` and `.` turned into `-`:

```sh
t=$(grep -l 'the random word' ~/.claude/projects/<folder>/*.jsonl | head -n 1)
test -n "$t" || echo "no transcript found"
want=$(mktemp); got=$(mktemp)
ls ~/.claude/skills | sort > "$want"
test -s "$want" || echo "the expected list is empty"
jq -r 'select(.type=="permission-mode") | .permissionMode' "$t" | sort -u
jq -c 'select(.type=="attachment" and .attachment.type=="environment") | .attachment.snapshot | {workingDirectory,isGitRepo}' "$t" | head -n 1
jq -r 'select(.type=="attachment" and .attachment.type=="instructions") | .attachment.files[] | "\(.type)\t\(.path)"' "$t" | sort -u
jq -r 'select(.type=="attachment" and .attachment.type=="skill_listing") | .attachment.names[]' "$t" | sort -u > "$got"
test -s "$got" || echo "the chat's skill list is empty"
comm -23 "$want" "$got"
rm -f "$want" "$got"
```

None of the three `echo` lines may print. The mode is the declared one, the folder is the chat's, the instructions list the user's file and the folder's `AGENTS.md`, and the last command prints nothing: every installed skill is in the chat's list. If it prints names, run the same reads on a terminal session in that folder and mode, and compare the process environments (`ps eww -p <pid>`): `CLAUDE_CONFIG_DIR`, `HOME` and the `claude` binary are the first suspects, and `targets.claude.configDir` and `targets.claude.executable` in `settings` fix the first and the last.
