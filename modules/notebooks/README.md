# notebooks

Install shared agent instructions for a notebook tree and optionally back up its Org files.
The Home Manager module defaults to `~/Notebooks`; each notebook is a directory containing `notebook.org`.

## Use

With [the dnix input available](../../README.md#use-a-module), add:

```nix
{ inputs, ... }: {
  imports = [ inputs.dnix.homeManagerModules.notebooks ];
  dnix.notebooks.enable = true;
}
```

See [the option definitions](default.nix) for `root` and `scopes`. Scopes contain lowercase letters; the default list is `[ "personal" ]`.

## Agent instructions

The module places [the notebook rules](AGENTS.md) at `<root>/AGENTS.md` and makes `<root>/CLAUDE.md` a symlink to it.
The symlink lets Claude load those rules when the notebook tree is supplied as an added directory; a file containing only `@AGENTS.md` does not serve that workflow. Sessions use the Developer tree as their working directory.

## Freezing the tree

Set `dnix.notebooks.frozen = true` once new work has moved elsewhere. `<root>/AGENTS.md` then holds [the frozen text](FROZEN.md) instead of the rules: the tree is kept for reading, nothing may be written in it, new work lives under `~/Work`, where `~/Work/AGENTS.md` says how to work, and notes and sources still go through the bilbo skills.
`<root>/CLAUDE.md` stays the symlink, and the backup keeps running as before.
The text assumes `~/Work`, the default `root` of [dwork](../ai/dwork/README.md); it is not derived from that option.
Nothing enforces the freeze: the text asks sessions not to write.

## Backup coverage

Backups are off by default and require Darwin because scheduling uses launchd. Enable `dnix.notebooks.backup.enable` and provide `repository` and `passwordCommand`; [backup options](backup.nix) also accept `credentialCommands`, `extraPaths` and `autoInit`.

At login and hourly, the agent snapshots every `notebook.org` under the root except paths inside `node_modules`, plus `extraPaths`. Other notebook contents, including `work/` and `assets/`, are outside the default coverage; include them explicitly if needed.

What is backed up depends on `dnix.notebooks.enable`. With it on, the agent snapshots the notebooks above plus `extraPaths`; if no `notebook.org` is found it backs up `extraPaths` alone. With it off, the backup does not need the notebooks tree: it snapshots `extraPaths` alone, and `extraPaths` must not be empty.

Before any restic call the run checks its targets. Every `extraPaths` entry must exist, and with notebooks on the root must be a folder. A missing one ends the run with a line naming it, a non-zero exit and no snapshot, forget or prune. With notebooks on, no `notebook.org` and no `extraPaths` is a failure too, with a line saying there is nothing to back up. Forget and prune run only after a snapshot that exited 0, and only then does the log end in `done`.

Snapshots are recorded under the short hostname (`hostname -s`) and grouped by host alone, so adding, moving or archiving a notebook does not start a new group. Give the backup a repository of its own: other snapshots from this host in the same repository would be thinned and pruned with the notebooks. The agent retains this host's snapshots at 48 hourly, 30 daily and 12 monthly, across every path set it has backed up, and prunes at most once a day.

The agent initializes the repository only when restic reports that it does not exist. Any other failure, such as a wrong password, a failing credential command or an unreachable repository, stops the run with restic's error in the log. A repository in a synced folder, such as Google Drive, looks missing until the folder has synced; set `autoInit = false` for it and run `restic-notebooks init` once by hand.

`restic-notebooks` runs restic with the repository and credentials configured for restore operations. Logs go to `~/.local/log/notebooks-backup.log`.

Password and credential commands run at backup time. Their command text enters the Nix store, so use commands that retrieve secrets rather than embedding secret values. Commands must resolve through the Home Manager profile and `/usr/bin:/bin`.
