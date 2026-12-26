# ai

One set of skills, agents and instructions for Claude Code, Codex and Antigravity CLI (`agy`). The Home Manager module renders each client's files and installs [dsession](launchers/dsession/README.md) for sessions spanning several directories. It can also keep the settings and instructions of [Linear's coding worker](launchers/linear-worker/README.md), and install [dwork](launchers/dwork/README.md), which starts a session from a Linear issue.

The shipped skills live in `shared/skills/`, each with a `SKILL.md` whose front matter says what it is for. The agents live in `shared/agents/` and most instruction sections in `shared/instructions/`. The secrets sections come from `secrets/`.

## Enable it

Add this module to a Home Manager configuration that receives `inputs` through `extraSpecialArgs`, as shown in the [root guide](../../README.md):

```nix
{ inputs, ... }:
{
  imports = [ inputs.dnix.homeManagerModules.ai ];
  dnix.ai = {
    enable = true;
    skipPermissions.enable = false;
  };
}
```

`skipPermissions.enable` defaults to `true`: Claude uses `bypassPermissions`, Codex uses `approval_policy = "never"` with `danger-full-access`, and agy uses `always-proceed`. It covers those three clients and not Linear's worker. The example disables that default. Claude and Codex configuration are enabled by default; enable agy with `dnix.ai.antigravity.enable = true`.

On macOS, also import `dnix.darwinModules.ai` into the nix-darwin configuration. It installs policy files outside the home directory using the primary user's Home Manager options. On NixOS, import `dnix.nixosModules.ai` beside Home Manager's NixOS module and set `dnix.ai.user` to the user whose options they come from. The consumer supplies the client executables. Claude's installer, `dnix.ai.claude.install.enable`, is off by default. It runs the vendor's install script at switch time when no `claude` is on `PATH`, so what it installs is not pinned. `dnix.ai.claude.patchModeBadge.enable` is also off by default and rewrites the installed binary. Both are in [the Claude module](harnesses/claude/default.nix).

## Protect a plan login

A client signed in with a subscription keeps its credential where the commands its agent runs can read it. `protectLogin.enable = true` makes Claude Code and Codex run those commands in their own sandbox:

- The three clients' credential files, what `protectLogin.credentials` adds and `CLAUDE_CODE_OAUTH_TOKEN` are hidden from those commands. On Linux so is `/run/user`, through which a command could start another outside the sandbox.
- The network stays open. Writes reach `/tmp` and the folders in `protectLogin.writable`: list every folder sessions start in. A repository in them can keep its git hooks and configuration writable, and git runs those outside the sandbox too.
- Hooks and MCP servers come only from the policy files, since they run outside the sandbox.
- Prompts stay off when `skipPermissions` is on.
- It hides files and one variable, not what a command can fetch. With op-agent on, those commands read every item of its vault, so a login or a key kept there is not protected.

Treat it as one layer: the vendors do not promise it stops a malicious command. agy has none, so any command it runs can read every login of that user.

On Linux, git ignores the empty files Claude's sandbox places in the session's folder, through Home Manager's `programs.git.ignores`: enable `programs.git`. In an unprivileged container whose `/proc/sys` is read-only, Claude's sandbox starts only inside a user and process namespace of its own, such as an outer `bwrap --unshare-user --unshare-pid --proc /proc`.

## Customize through options

Add or override `dnix.ai.skills.<name>` and `dnix.ai.agents.<name>` with `source`, `settings` and `packages`; disable an entry with `enable = false`. A source is a skill directory or a Claude-format agent file. Settings render to `~/.config/ai/settings/<name>.json`. `dnix.ai.skills.orchestrate.settings.roles` sets the model, and optionally the effort, of each role in the teams that skill leads: `plan`, `planAudit`, `work`, `review` and `audit`. The harnesses own their generated files.

Skills with a `secrets.nix` or `requires.nix` are disabled by default. Enable them after supplying their required settings. Secret-reading skills also need `dnix.ai.secrets.readCommand`, or [op-agent](secrets/default.nix); the [credential helper](shared/lib/credential.py) reads references at use time. A skill whose `settings.readCommand` is set reads its own secrets with that command instead, for secrets kept where the shared reader cannot see them. With `opAgent.tokenFile` the SECRETS instruction names op-agent as the only way to a secret, and `opAgent.write` adds how to create and edit items.

Global instructions are ordered sections in `dnix.ai.instructions`, or `NN-name.md` files supplied through `instructionDirs`. Disable a shipped section by its name without the numeric prefix. A file in `instructionDirs` whose section name matches one in `shared/instructions/` is ignored; replace a shipped section through `dnix.ai.instructions.<name>.text`. Client-specific settings and hooks live under `dnix.ai.claude`, `dnix.ai.codex` and `dnix.ai.antigravity`. `dnix.ai.antigravity.extraInstructions` and `dnix.ai.codex.extraInstructions` append text to agy's and Codex's global files, for rules kept above a repository root, which neither reads. To drop the shipped NOTES section, set `dnix.ai.instructions.notes.enable = false`. The LEVELS section, which tells a session when to load the `orchestrate` skill before it changes a repository, is left out when that skill is off. `dnix.ai.reviewLenses` adds lens briefs for the review skill under `~/.config/ai/review-lenses/`.

Normally, shared files come from the Nix store. Set `dnix.ai.devTree` to a live `shared` checkout for skill and helper edits without a switch. Agents are rendered per client and still come from the store. The shared instructions and `docs-researcher` agent expect the consumer to install bilbo separately.

## Find the definitions

| Concern | Source |
|---|---|
| Skills, agents, instructions and shared settings | [default.nix](default.nix) |
| Shared tree, installed as `~/.config/ai/common` | [shared](shared) |
| Texts that several skills read | [shared/references](shared/references) |
| Helpers shared by skill scripts | [shared/lib](shared/lib/README.md) |
| Pinned-versions hook, wired for Claude Code and agy | [check-pinned-versions.sh](shared/hooks/check-pinned-versions.sh) |
| Claude configuration | [harnesses/claude](harnesses/claude/default.nix) |
| Codex configuration | [harnesses/codex](harnesses/codex/default.nix) |
| agy configuration | [harnesses/antigravity](harnesses/antigravity/default.nix) |
| Linked-directory sessions | [dsession](launchers/dsession/README.md) |
| Sessions from a Linear issue | [dwork](launchers/dwork/README.md) |
| Linear worker configuration | [launchers/linear-worker](launchers/linear-worker/README.md) |
| 1Password service-account wrapper, and `dnix.ai.secrets.readCommand` | [secrets](secrets/default.nix) |
| macOS policy installation | [darwin.nix](darwin.nix) |
| NixOS policy installation | [nixos.nix](nixos.nix) |

## Check changes

From the repository root:

```sh
nix flake check
```

The [AI checks](tests/default.nix) register tests beside their implementations. `ai-nixos` evaluates the module for an x86_64-linux guest without building it. The `ai-codex-skill-budget` check measures the shipped skill descriptions; consumers should also check their full installed set with the [budget script](harnesses/codex/tests/codex-skill-budget.py), exported as `lib.ai.codexSkillBudget`. Keep routing descriptions short, including their exclusions, because Codex can truncate the skill list when it exceeds its description budget.
