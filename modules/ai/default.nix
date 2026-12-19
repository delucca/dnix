{ config, lib, pkgs, ... }:

let
  cfg = config.dnix.ai;
  json = pkgs.formats.json { };

  # One store copy: skill scripts find ../../lib by resolving their own path,
  # so every skill must sit inside this tree, never in a store path of its own.
  shared = builtins.path { path = ./harnesses/shared; name = "ai-shared"; };
  sharedLink = if cfg.devTree == null then "${shared}" else config.lib.file.mkOutOfStoreSymlink cfg.devTree;

  entries = kind: dir: lib.attrNames (lib.filterAttrs (_: t: t == kind) (builtins.readDir dir));

  entryType = description: lib.types.submodule {
    options = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Whether to install this ${description}.";
      };
      source = lib.mkOption {
        type = lib.types.nullOr (lib.types.either lib.types.path lib.types.str);
        default = null;
        description = "The ${description}'s directory or file. A path outside the store is linked live.";
      };
      settings = lib.mkOption {
        inherit (json) type;
        default = { };
        description = "Rendered to ~/.config/ai/settings/<name>.json for the ${description} to read.";
      };
      packages = lib.mkOption {
        type = lib.types.listOf lib.types.package;
        default = [ ];
        description = "Packages the ${description} needs, installed only while it is enabled.";
      };
    };
  };

  enabled = lib.filterAttrs (_: e: e.enable);
  link = src:
    let s = toString src;
    in if lib.hasPrefix builtins.storeDir s then s else config.lib.file.mkOutOfStoreSymlink s;

  sectionsOf = dir:
    lib.concatMap (f:
      let m = builtins.match "([0-9]+)-([a-z0-9-]+)\\.md" f;
      in lib.optional (m != null) (lib.nameValuePair (builtins.elemAt m 1) {
        order = lib.toInt (builtins.elemAt m 0);
        source = dir + "/${f}";
      }))
    (builtins.attrNames (builtins.readDir dir));

  skillPackages = name:
    let f = ./harnesses/shared/skills + "/${name}/packages.nix";
    in lib.optionals (builtins.pathExists f) (import f { inherit pkgs; });

  secretsFile = name: ./harnesses/shared/skills + "/${name}/secrets.nix";
  readsSecrets = name: builtins.pathExists (secretsFile name);

  requiresFile = name: ./harnesses/shared/skills + "/${name}/requires.nix";
  required = name: let f = requiresFile name; in if builtins.pathExists f then import f else [ ];
in
{
  imports = [ ./dsession ./dwork ./op-agent ./harnesses/claude ./harnesses/codex ./harnesses/antigravity ./harnesses/linear-worker ];

  options.dnix.ai = {
    enable = lib.mkEnableOption "the agent stack";

    skills = lib.mkOption {
      type = lib.types.attrsOf (entryType "skill");
      default = { };
      description = "Skills every enabled harness loads, by name. A consumer adds its own, overrides a shipped one's source, or sets enable = false.";
    };

    agents = lib.mkOption {
      type = lib.types.attrsOf (entryType "agent");
      default = { };
      description = "Agents every enabled harness loads, by name, each a Claude-format markdown file.";
    };

    instructionDirs = lib.mkOption {
      type = lib.types.listOf lib.types.path;
      default = [ ];
      description = "Folders of NN-name.md sections added to the instructions.";
    };

    instructions = lib.mkOption {
      type = lib.types.attrsOf (lib.types.submodule ({ config, ... }: {
        options = {
          enable = lib.mkOption {
            type = lib.types.bool;
            default = true;
            description = "Whether to include this section.";
          };
          order = lib.mkOption { type = lib.types.int; };
          source = lib.mkOption { type = lib.types.nullOr lib.types.path; default = null; };
          text = lib.mkOption {
            type = lib.types.str;
            default = lib.optionalString (config.source != null) (builtins.readFile config.source);
          };
        };
      }));
      default = { };
      description = "The global instructions every harness loads, concatenated by order. A consumer turns a shipped section off by name with enable = false.";
    };

    instructionsText = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      description = "The composed instructions.";
    };

    reviewLenses = lib.mkOption {
      type = lib.types.listOf lib.types.path;
      default = [ ];
      description = "Extra lens briefs for the review skill, linked under ~/.config/ai/review-lenses/.";
    };

    secrets.readCommand = lib.mkOption {
      type = lib.types.nullOr (lib.types.listOf lib.types.str);
      default = if cfg.opAgent.enable then [ "op-agent" "read" ] else null;
      defaultText = lib.literalExpression ''if dnix.ai.opAgent.enable then [ "op-agent" "read" ] else null'';
      example = [ "op" "read" ];
      description = "The command a skill runs, with a secret's reference appended, to read it at use time. A skill that reads secrets needs it set.";
    };

    skipPermissions.enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Run every harness without permission prompts, and without a sandbox unless protectLogin is on.";
    };

    protectLogin = {
      enable = lib.mkEnableOption "keeping a plan login from the commands an agent runs: Claude Code and Codex run them in their own sandbox, with the network open and the three clients' credentials hidden. agy has no such layer";
      writable = lib.mkOption {
        type = lib.types.listOf lib.types.str;
        default = [ ];
        example = [ "~/Developer" ];
        description = "Folders those commands, and Claude Code's file tools, may write. Claude Code adds the one a session starts in and Codex does not, so list every folder sessions start in. Activation creates the ones under ~/, since a missing folder has no effect.";
      };
      credentials = lib.mkOption {
        type = lib.types.listOf lib.types.str;
        description = "Files and folders those commands may not read, added to the three clients' own.";
      };
    };

    devTree = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "/home/me/src/dnix/modules/ai/harnesses/shared";
      description = "A live checkout of harnesses/shared to link the shipped skills and ~/.config/ai/common from. Agents are rendered per harness, so they always come from the store.";
    };

    resolved = lib.mkOption {
      type = lib.types.attrs;
      readOnly = true;
      internal = true;
      description = "The enabled skills and agents, name to link target, as the harnesses install them.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = lib.mapAttrsToList (name: e: {
      assertion = e.source != null;
      message = "dnix.ai: '${name}' has no source; a typo in a skill or agent name?";
    }) (cfg.skills // cfg.agents)
    ++ lib.mapAttrsToList (name: _: {
      assertion = cfg.secrets.readCommand != null;
      message = "dnix.ai: '${name}' reads secrets; set dnix.ai.secrets.readCommand or enable dnix.ai.opAgent.";
    }) (lib.filterAttrs (name: _: readsSecrets name) (enabled cfg.skills))
    ++ lib.concatLists (lib.mapAttrsToList (name: e: map (key: {
      assertion = e.settings ? ${key};
      message = "dnix.ai: '${name}' needs dnix.ai.skills.${name}.settings.${key}.";
    }) (required name)) (enabled cfg.skills))
    ++ lib.mapAttrsToList (name: s: {
      assertion = s.source != null || s.text != "";
      message = "dnix.ai: instruction '${name}' has no source or text; a typo in its name?";
    }) cfg.instructions;

    dnix.ai.skills = lib.genAttrs (entries "directory" ./harnesses/shared/skills) (name: {
      source = lib.mkDefault (if cfg.devTree == null then "${shared}/skills/${name}" else "${cfg.devTree}/skills/${name}");
      packages = skillPackages name;
    } // lib.optionalAttrs (readsSecrets name || required name != [ ]) {
      enable = lib.mkDefault false;
    } // lib.optionalAttrs (readsSecrets name) {
      settings.secrets = lib.mapAttrs (_: lib.mkDefault) (import (secretsFile name) { inherit (cfg.opAgent) vault; });
    });

    dnix.ai.agents = lib.listToAttrs (map (f: lib.nameValuePair (lib.removeSuffix ".md" f) {
      source = lib.mkDefault "${shared}/agents/${f}";
    }) (lib.filter (lib.hasSuffix ".md") (entries "regular" ./harnesses/shared/agents)));

    dnix.ai.instructions = lib.mkMerge [
      (lib.listToAttrs (lib.concatMap sectionsOf ([ ./harnesses/shared/instructions ] ++ cfg.instructionDirs)))
      {
        dependency-sources = {
          enable = lib.mkDefault cfg.skills.use-context7.enable;
          order = 55;
          source = ./dependency-sources.md;
        };
      }
    ];
    dnix.ai.instructionsText = lib.concatMapStrings (s: s.text) (lib.sortOn (s: s.order) (lib.attrValues (enabled cfg.instructions)));

    dnix.ai.protectLogin.credentials = [
      "~/.claude/.credentials.json"
      "~/.codex/auth.json"
      "~/.gemini/antigravity-cli/antigravity-oauth-token"
    ]
    ++ lib.optional pkgs.stdenv.hostPlatform.isLinux "/run/user";

    dnix.ai.resolved = {
      skills = lib.mapAttrs (_: e: link e.source) (enabled cfg.skills);
      agents = lib.mapAttrs (_: e: link e.source) (enabled cfg.agents);
      agentFiles = lib.mapAttrs (_: e: e.source) (enabled cfg.agents);
    };

    # ~/.config/ai used to be one link into the store; home-manager cannot
    # turn that into the directory below in place.
    home.activation.aiConfigDir = lib.hm.dag.entryBefore [ "checkLinkTargets" ] ''
      if [ -L "$HOME/.config/ai" ]; then
        run rm "$HOME/.config/ai"
      fi
    '';

    home.activation.aiWritable = lib.mkIf cfg.protectLogin.enable (lib.hm.dag.entryAfter [ "writeBoundary" ]
      (lib.concatMapStrings (p: "run mkdir -p \"$HOME/${lib.removePrefix "~/" p}\"\n")
        (lib.filter (lib.hasPrefix "~/") cfg.protectLogin.writable)));

    home.file = {
      ".config/ai/common".source = sharedLink;
    }
    // lib.mapAttrs' (name: e: lib.nameValuePair ".config/ai/settings/${name}.json" {
      source = json.generate "${name}.json" e.settings;
    }) (lib.filterAttrs (_: e: e.settings != { }) (enabled cfg.skills // enabled cfg.agents))
    // lib.listToAttrs (map (p: lib.nameValuePair ".config/ai/review-lenses/${baseNameOf p}" { source = p; }) cfg.reviewLenses)
    // lib.optionalAttrs (cfg.secrets.readCommand != null) {
      ".config/ai/secrets.json".source = json.generate "secrets.json" { inherit (cfg.secrets) readCommand; };
    };

    home.packages = lib.concatMap (e: e.packages) (lib.attrValues (enabled cfg.skills // enabled cfg.agents))
      ++ [ pkgs.uv pkgs.pandoc pkgs.ghostscript pkgs.poppler-utils ]
      ++ lib.optionals pkgs.stdenv.hostPlatform.isLinux [ pkgs.jq pkgs.python3 ];
  };
}
