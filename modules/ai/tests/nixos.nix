{ pkgs, nixpkgs, home-manager }:

let
  lib = pkgs.lib;
  guest = ai: (nixpkgs.lib.nixosSystem {
    modules = [
      ../../guest
      ../nixos.nix
      home-manager.nixosModules.home-manager
      {
        dnix.guest = {
          adminUser = "admin";
          workUser = "worker";
        };
        dnix.ai.user = "worker";
        home-manager.users.worker = {
          imports = [ ../default.nix ];
          dnix.ai = { enable = true; antigravity.enable = true; } // ai;
          home.stateVersion = "26.05";
        };
      }
    ];
  }).config;

  open = guest { };
  protected = guest { protectLogin = { enable = true; writable = [ "~/Developer" ]; }; };
  reads = guest { opAgent = { enable = true; tokenFile = "/run/op-agent/token"; }; };
  explicit = guest { opAgent = { enable = true; tokenFile = "/run/op-agent/token"; }; secrets.readCommand = [ "my" "read" ]; };
  shadowed = guest { skills.use-context7.enable = true; instructionDirs = [ ./instructions ]; };
  writes = guest { opAgent = { enable = true; tokenFile = "/run/op-agent/token"; write = true; }; };
  leaderless = guest { skills.orchestrate.enable = false; };
  planning = guest { skills.organize-work = { enable = true; settings.map = "/home/worker/map.md"; }; };
  worker = guest { linearWorker = { enable = true; settings.permissionMode = "auto"; instructions = ../README.md; }; };
  home = c: c.home-manager.users.worker;
  secrets = c: (home c).dnix.ai.instructions.secrets.text;
  evaluates = c: lib.isString (builtins.unsafeDiscardStringContext c.system.build.toplevel.drvPath);
  told = guest { antigravity = { enable = true; extraInstructions = lib.mkMerge [ "## One" (lib.mkBefore "## Two\n") ]; }; };
  bare = guest { antigravity = { enable = true; extraInstructions = "## Tree"; }; };
  codexTold = guest { codex = { enable = true; extraInstructions = lib.mkMerge [ "## One" (lib.mkBefore "## Two\n") ]; }; };
  codexBare = guest { codex = { enable = true; extraInstructions = "## Tree"; }; };
  codexOpen = guest { codex.enable = true; };
  codexFile = c: (home c).home.file.".codex/AGENTS.md".text;
  agyFile = c: (home c).home.file.".gemini/AGENTS.md".text;

  cases = {
    "a guest evaluates" = evaluates open;
    "a guest that protects the login evaluates" = evaluates protected;
    "a guest with the Linear worker evaluates, installs its instructions and looks for the worker under XDG_DATA_HOME or the share folder" =
      evaluates worker
      && (home worker).home.file ? ".linear/AGENTS.md"
      && lib.hasInfix "/home/worker/.local/share" (builtins.unsafeDiscardStringContext (home worker).home.activation.linearWorkerSettings.data)
      && lib.hasInfix "XDG_DATA_HOME" (builtins.unsafeDiscardStringContext (home worker).home.activation.linearWorkerSettings.data)
      && lib.hasInfix "linear-coding-worker/linear-local-coding-worker" (builtins.unsafeDiscardStringContext (home worker).home.activation.linearWorkerSettings.data);
    "the work user has no sudo" = !(lib.elem "wheel" open.users.users.worker.extraGroups);
    "the work user lingers" = open.users.users.worker.linger;
    "Claude's policy file is the work user's" =
      open.environment.etc."claude-code/managed-settings.json".source == "${(home open).dnix.ai.claude.managedSettings}/managed-settings.json";
    "Codex has full access and no requirements by default" =
      (home open).dnix.ai.codex.settings.sandbox_mode == "danger-full-access" && !(open.environment.etc ? "codex/requirements.toml");
    "Claude has no sandbox by default" = !((home open).dnix.ai.claude.settings ? sandbox);
    "a protected login turns Codex's full access off" =
      !((home protected).dnix.ai.codex.settings ? sandbox_mode) && protected.environment.etc ? "codex/requirements.toml";
    "a protected login hides the credentials and the user's D-Bus from both clients" =
      let
        settings = (home protected).dnix.ai.claude.settings;
        hidden = [ "~/.claude/.credentials.json" "~/.codex/auth.json" "/run/user" ];
        all = lib.all (p: lib.elem p hiddenByCodex && lib.elem { path = p; mode = "deny"; } settings.sandbox.credentials.files) hidden;
        hiddenByCodex = (home protected).dnix.ai.codex.requirements.permissions.filesystem.deny_read;
      in all && lib.elem "Read(//proc)" settings.permissions.deny && lib.elem "Read(//run/user)" settings.permissions.deny;
    "a protected login leaves /tmp to both clients" =
      lib.elem "/tmp" (home protected).dnix.ai.claude.settings.sandbox.filesystem.allowWrite
      && (home protected).dnix.ai.codex.requirements.permissions.protect-login.filesystem.":slash_tmp" == "write";
    "a protected login admits no MCP server" =
      (home protected).dnix.ai.claude.settings.allowedMcpServers == [ ] && (home protected).dnix.ai.codex.requirements.mcp_servers == { };
    "a protected login keeps the prompts off" =
      (home protected).dnix.ai.claude.settings.permissions.defaultMode == "bypassPermissions"
      && (home protected).dnix.ai.codex.settings.approval_policy == "never";
    "a machine with a token file is told of no other way to a secret" =
      lib.hasInfix "the only way to a secret" (secrets reads) && !(lib.hasInfix "Touch ID" (secrets reads));
    "only a machine that may write is told how to write an item" =
      lib.hasInfix "item create" (secrets writes) && !(lib.hasInfix "item create" (secrets reads));
    "the read command is unset without op-agent" = (home open).dnix.ai.secrets.readCommand == null;
    "op-agent supplies the read command" = (home reads).dnix.ai.secrets.readCommand == [ "op-agent" "read" ];
    "an explicit read command wins over op-agent's and is the one secrets.json holds" =
      (home explicit).dnix.ai.secrets.readCommand == [ "my" "read" ]
      && (home explicit).home.file.".config/ai/secrets.json".source.value == builtins.toJSON { readCommand = [ "my" "read" ]; };
    "dependency-sources renders at order 55 from the shipped file, and a same-named file in instructionDirs is dropped" =
      (home shadowed).dnix.ai.instructions.dependency-sources.order == 55
      && lib.hasInfix (builtins.readFile ../shared/instructions/55-dependency-sources.md) (home shadowed).dnix.ai.instructionsText
      && !(lib.hasInfix (builtins.readFile ./instructions/56-dependency-sources.md) (home shadowed).dnix.ai.instructionsText);
    "the LEVELS section is there only with the orchestrate skill" =
      lib.hasInfix (builtins.readFile ../shared/instructions/65-levels.md) (home open).dnix.ai.instructionsText
      && !(lib.hasInfix "## LEVELS" (home leaderless).dnix.ai.instructionsText);
    "plan-day is on only with organize-work" =
      !(home open).dnix.ai.skills.plan-day.enable && (home planning).dnix.ai.skills.plan-day.enable;
    "the SECRETS instruction names the vault" = !(lib.hasInfix "@vault@" (secrets writes));
    "agy's global file is the shared instructions alone by default" =
      agyFile open == (home open).dnix.ai.instructionsText;
    "agy's extra instructions follow the shared ones after one newline, merged in order and otherwise as given" =
      agyFile told == (home told).dnix.ai.instructionsText + "\n## Two\n\n## One"
      && agyFile bare == (home bare).dnix.ai.instructionsText + "\n## Tree";
    "Codex's global file is the shared instructions alone by default" =
      codexFile codexOpen == (home codexOpen).dnix.ai.instructionsText;
    "Codex's extra instructions follow the shared ones after one newline, merged in order and otherwise as given" =
      codexFile codexTold == (home codexTold).dnix.ai.instructionsText + "\n## Two\n\n## One"
      && codexFile codexBare == (home codexBare).dnix.ai.instructionsText + "\n## Tree";
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "ai-nixos" { } (
  if failed == [ ] then "echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} cases"} | tee $out"
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
