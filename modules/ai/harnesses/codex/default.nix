# ~/.codex/config.toml belongs to Codex (project and hook trust live there),
# so policy goes to /etc/codex/managed_config.toml and requirements.toml, which
# darwinModules.ai or nixosModules.ai installs from dnix.ai.codex. Codex ignores
# an invalid managed value without a word and falls back to prompts: run `codex
# doctor` after a change.
{ config, lib, pkgs, ... }:

let
  ai = config.dnix.ai;
  cfg = ai.codex;
  tomlFormat = pkgs.formats.toml { };
  jsonFormat = pkgs.formats.json { };

  # Charged to the same skill budget as the farm, and covered by it.
  disabledPlugins = [
    "documents@openai-primary-runtime"
    "pdf@openai-primary-runtime"
    "presentations@openai-primary-runtime"
    "spreadsheets@openai-primary-runtime"
    "template-creator@openai-primary-runtime"
    "visualize@openai-bundled"
  ];

  agentToml = import ./agent-toml.nix { inherit pkgs; };
  agentsToml = pkgs.runCommand "codex-agents" { } ''
    mkdir -p $out
    ${agentToml}/bin/codex-agent-toml $out ${lib.concatStringsSep " " (lib.attrValues ai.resolved.agentFiles)}
  '';

  hooksFile = ".codex/hooks.json";
  hooks = pkgs.writeText "codex-hooks.json" (builtins.toJSON cfg.hooks + "\n");
in
{
  options.dnix.ai.codex = {
    enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Install the skills, agents and instructions for Codex.";
    };

    settings = lib.mkOption {
      inherit (tomlFormat) type;
      default = { };
      description = "/etc/codex/managed_config.toml; tables merge key by key.";
    };

    hooks = lib.mkOption {
      inherit (jsonFormat) type;
      default = { };
      description = "The whole ~/.codex/hooks.json document; not written while empty.";
    };

    requirements = lib.mkOption {
      inherit (tomlFormat) type;
      default = { };
      description = "/etc/codex/requirements.toml, the limits no other Codex setting can widen; not written while empty.";
    };

    extraInstructions = lib.mkOption {
      type = lib.types.lines;
      default = "";
      description = "Text appended to ~/.codex/AGENTS.md after the shared instructions and one newline, exactly as given, for rules kept above a repository root, which Codex does not read.";
    };

    managedConfig = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      description = "The rendered managed_config.toml.";
    };

    managedRequirements = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      description = "The rendered requirements.toml.";
    };
  };

  config = lib.mkIf (ai.enable && cfg.enable) {
    dnix.ai.codex.settings = {
      plugins = lib.genAttrs disabledPlugins (_: { enabled = false; });
    } // lib.optionalAttrs ai.skipPermissions.enable ({
      approval_policy = "never";
    } // lib.optionalAttrs (!ai.protectLogin.enable) {
      # approval_policy alone turns every prompt into a silent sandbox failure.
      sandbox_mode = "danger-full-access";
    });

    dnix.ai.codex.requirements = lib.mkIf ai.protectLogin.enable {
      default_permissions = "protect-login";
      allowed_permission_profiles.protect-login = true;
      allow_managed_hooks_only = true;
      mcp_servers = { };
      permissions = {
        protect-login = {
          # No :workspace_roots: Codex keeps their .git read-only and commits fail.
          filesystem = { ":root" = "read"; ":tmpdir" = "write"; ":slash_tmp" = "write"; }
            // lib.genAttrs ai.protectLogin.writable (_: "write");
          network.enabled = true;
        };
        filesystem.deny_read = ai.protectLogin.credentials;
      };
    };

    dnix.ai.codex.managedConfig = tomlFormat.generate "codex-managed_config.toml" cfg.settings;
    dnix.ai.codex.managedRequirements = tomlFormat.generate "codex-requirements.toml" cfg.requirements;

    # ~/.codex/agents used to be one store link; home-manager backs up the
    # files it sees through it instead of replacing it, which fails read-only.
    home.activation.codexAgentsDir = lib.hm.dag.entryBefore [ "checkLinkTargets" ] ''
      if [ -L "$HOME/.codex/agents" ] && [[ "$(readlink "$HOME/.codex/agents")" == /nix/store/* ]]; then
        run rm "$HOME/.codex/agents"
      fi
    '';

    # Copied, not linked: a wrapper may merge its own hooks into this file and
    # write a .bak beside it, which a read-only link refuses. Codex keys hook
    # trust by this path, so it asks again only when the content changes.
    home.activation.codexHooks = lib.mkIf (cfg.hooks != { }) (lib.hm.dag.entryAfter [ "linkGeneration" ] ''
      run rm -f "$HOME/${hooksFile}"
      run install -m 0644 -D ${hooks} "$HOME/${hooksFile}"
    '');

    # On PATH for dsession, which renders linked directories' agents with it.
    home.packages = [ agentToml ];

    home.file = {
      ".codex/AGENTS.md".text = ai.instructionsText
        + lib.optionalString (cfg.extraInstructions != "") ("\n" + cfg.extraInstructions);
      # Per file, so a plugin's setup can write its own agents beside these.
      ".codex/agents" = { source = agentsToml; recursive = true; };
    }
    // lib.mapAttrs' (name: src: lib.nameValuePair ".codex/skills/${name}" { source = src; }) ai.resolved.skills;
  };
}
