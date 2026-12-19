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
          node = "example-node";
          vmid = 105;
          hwaddr = "02:00:00:00:00:01";
          adminUser = "admin";
          workUser = "worker";
        };
        dnix.ai.user = "worker";
        home-manager.users.worker = {
          imports = [ ../default.nix ../../developer ];
          dnix.ai = { enable = true; antigravity.enable = true; } // ai;
          home.stateVersion = "26.05";
        };
      }
    ];
  }).config;

  open = guest { };
  protected = guest { protectLogin = { enable = true; writable = [ "~/Developer" ]; }; };
  reads = guest { opAgent = { enable = true; tokenFile = "/run/op-agent/token"; }; };
  writes = guest { opAgent = { enable = true; tokenFile = "/run/op-agent/token"; write = true; }; };
  worker = guest { linearWorker = { enable = true; settings.permissionMode = "auto"; instructions = ../README.md; }; };
  home = c: c.home-manager.users.worker;
  secrets = c: (home c).dnix.ai.instructions.secrets.text;
  evaluates = c: lib.isString (builtins.unsafeDiscardStringContext c.system.build.toplevel.drvPath);
  alone = system: developer: (home-manager.lib.homeManagerConfiguration {
    pkgs = nixpkgs.legacyPackages.${system};
    modules = [
      ../../developer
      {
        home = { username = "person"; homeDirectory = "/home/person"; stateVersion = "26.05"; };
        dnix.developer = developer;
      }
    ];
  }).config;
  roster = {
    enable = true;
    gitPath = "/opt/git/bin";
    repositories = [ { path = "group/repo"; url = "https://example.com/group/repo.git"; } ];
  };
  clonePaths = c: lib.drop 1 (lib.splitString "PATH=\"" c.home.activation.developerClone.data);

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
    "the SECRETS instruction names the vault" = !(lib.hasInfix "@vault@" (secrets writes));
    "on Linux the clones find the machine's git first and nixpkgs' git and ssh last" =
      let
        p = lib.splitString ":" (home open).dnix.developer.gitPath;
        linux = nixpkgs.legacyPackages.x86_64-linux;
      in !(lib.any (lib.hasInfix "homebrew") p)
        && lib.elem "/run/current-system/sw/bin" p
        && lib.concatStringsSep ":" (lib.drop (lib.length p - 2) p) == lib.makeBinPath [ linux.git linux.openssh ];
    "on the Mac the clones' PATH is unchanged" =
      (alone "aarch64-darwin" { }).dnix.developer.gitPath == "/home/person/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin";
    "a gitPath the consumer sets is every clone command's PATH on both systems" =
      lib.all (system: let s = clonePaths (alone system roster); in s != [ ] && lib.all (lib.hasPrefix "/opt/git/bin\"") s)
        [ "x86_64-linux" "aarch64-darwin" ];
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "ai-nixos" { } (
  if failed == [ ] then "echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} cases"} | tee $out"
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
