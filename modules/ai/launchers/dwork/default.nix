{ config, lib, pkgs, ... }:

let
  ai = config.dnix.ai;
  cfg = ai.dwork;
in
{
  options.dnix.ai.dwork = {
    enable = lib.mkEnableOption "dwork, which starts a client session in a Linear issue's own folder";
    root = lib.mkOption {
      type = lib.types.strMatching "~/[^/]+(/[^/]+)*";
      default = "~/Work";
      description = "The tree of issue folders, under the home folder. Home Manager writes its AGENTS.md.";
    };
    harness = lib.mkOption {
      type = lib.types.enum [ "claude" "codex" "agy" ];
      default = "claude";
      description = "The client a session starts with unless --harness names another.";
    };
    cwd = lib.mkOption {
      type = lib.types.nullOr (lib.types.strMatching "~/[^/]+(/[^/]+)*");
      default = null;
      description = "The folder every session starts in, under the home folder. Null starts each in its issue's folder. Codex and Claude only: agy is refused.";
    };
    issuesUnder = lib.mkOption {
      type = lib.types.strMatching "[A-Za-z0-9_-]*";
      default = "";
      description = "A folder name inside the project folder that holds the issue folders, such as work. Empty puts them in the project folder.";
    };
    instructions = lib.mkOption {
      type = lib.types.path;
      default = ./AGENTS.md;
      description = "The text of the root's AGENTS.md. The shipped one describes one folder per issue, so set it with cwd or issuesUnder.";
    };
    reader = lib.mkOption {
      type = lib.types.nullOr (lib.types.nonEmptyListOf lib.types.str);
      default = null;
      description = "The command that reads issues and comments on them, as dwork's README describes. Null is the use-linear skill's script.";
    };
    launch = lib.genAttrs [ "claude" "codex" "agy" ] (harness: lib.mkOption {
      type = lib.types.nonEmptyListOf lib.types.str;
      default = [ harness ];
      description = "The words that start ${harness}: the bare name, or one of dnix.ai.dsession.wrappers.";
    });
    startComment = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Whether a new session comments on the issue with the harness, the machine and the folder.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = ai.enable;
        message = "dnix.ai.dwork needs dnix.ai: enable it.";
      }
      {
        assertion = (cfg.cwd == null && cfg.issuesUnder == "") || cfg.instructions != ./AGENTS.md;
        message = "dnix.ai.dwork.cwd and issuesUnder change where a session works: set dnix.ai.dwork.instructions, the shipped text describes one folder per issue.";
      }
      {
        assertion = !(cfg.cwd != null && cfg.harness == "agy");
        message = "dnix.ai.dwork.cwd cannot go with harness agy: its store tells sessions apart by their folders.";
      }
      {
        assertion = ai.dsession.enable;
        message = "dnix.ai.dwork starts clients through dsession: enable dnix.ai.dsession.";
      }
      {
        assertion = cfg.reader != null || (ai.skills.use-linear or { enable = false; }).enable;
        message = "dnix.ai.dwork reads issues through the use-linear skill: enable dnix.ai.skills.use-linear, or set dnix.ai.dwork.reader.";
      }
    ] ++ map
      (harness: {
        assertion = cfg.launch.${harness} == [ harness ]
          || (lib.last cfg.launch.${harness} == harness && lib.elem cfg.launch.${harness} ai.dsession.wrappers);
        message = "dnix.ai.dwork.launch.${harness} is [ \"${harness}\" ] or one of dnix.ai.dsession.wrappers that ends in ${harness}.";
      })
      [ "claude" "codex" "agy" ];

    home.packages = [ (pkgs.writers.writePython3Bin "dwork" { flakeIgnore = [ "E501" ]; } (builtins.readFile ./dwork.py)) ];

    xdg.configFile."dwork/config.json".text = builtins.toJSON {
      inherit (cfg) root harness launch startComment cwd issuesUnder;
      linear =
        if cfg.reader != null then cfg.reader
        else [ "${pkgs.uv}/bin/uv" "run" "${ai.resolved.skills.use-linear}/scripts/linear.py" ];
    };

    home.file."${lib.removePrefix "~/" cfg.root}/AGENTS.md".source = cfg.instructions;
  };
}
