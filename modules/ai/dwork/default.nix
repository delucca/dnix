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
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = ai.enable && (ai.skills.use-linear or { enable = false; }).enable;
      message = "dnix.ai.dwork reads issues through the use-linear skill: enable dnix.ai and dnix.ai.skills.use-linear.";
    }];

    home.packages = [ (pkgs.writers.writePython3Bin "dwork" { flakeIgnore = [ "E501" ]; } (builtins.readFile ./dwork.py)) ];

    xdg.configFile."dwork/config.json".text = builtins.toJSON {
      inherit (cfg) root harness;
      linear = [ "${pkgs.uv}/bin/uv" "run" "${ai.resolved.skills.use-linear}/scripts/linear.py" ];
    };

    home.file."${lib.removePrefix "~/" cfg.root}/AGENTS.md".source = ./AGENTS.md;
  };
}
