{ config, lib, pkgs, ... }:

let
  cfg = config.dnix.ai.dsession;
in
{
  options.dnix.ai.dsession = {
    enable = lib.mkOption {
      type = lib.types.bool;
      default = config.dnix.ai.enable;
      defaultText = lib.literalExpression "config.dnix.ai.enable";
    };
    wrappers = lib.mkOption {
      type = lib.types.listOf (lib.types.listOf lib.types.str);
      default = [ ];
    };
    script = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      default = pkgs.runCommand "dsession-script" { } ''
        { echo '#!/usr/bin/env python3'; cat ${./dsession.py}; } > $out
        chmod +x $out
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = lib.all (w: lib.length w > 1 && lib.elem (lib.last w) [ "codex" "claude" "agy" ]) cfg.wrappers;
      message = "dnix.ai.dsession.wrappers: each wrapper has more than one word and ends in codex, claude or agy.";
    }];
    home.packages = [ (pkgs.writers.writePython3Bin "dsession" { flakeIgnore = [ "E501" ]; } (builtins.readFile ./dsession.py)) ];
    xdg.configFile."dsession/config.json" = lib.mkIf (cfg.wrappers != [ ]) {
      text = builtins.toJSON { inherit (cfg) wrappers; };
    };
  };
}
