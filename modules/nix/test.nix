{ pkgs }:

let
  inherit (pkgs) lib;
  standIn = {
    options.nix = {
      gc = {
        automatic = lib.mkOption { type = lib.types.bool; default = false; };
        options = lib.mkOption { type = lib.types.str; default = ""; };
      };
      optimise.automatic = lib.mkOption { type = lib.types.bool; default = false; };
      settings = {
        experimental-features = lib.mkOption { type = lib.types.listOf lib.types.str; default = [ ]; };
        min-free = lib.mkOption { type = lib.types.int; default = 0; };
        max-free = lib.mkOption { type = lib.types.int; default = 0; };
      };
    };
  };
  eval = config: (lib.evalModules { modules = [ ./default.nix standIn config ]; }).config.nix;

  on = eval { dnix.nix.enable = true; };
  consumer = eval { dnix.nix.enable = true; nix.gc.automatic = false; };
  off = eval { };

  cases = {
    "on, garbage collection and store optimisation run automatically" = on.gc.automatic && on.optimise.automatic;
    "on, flakes are among the experimental features" = lib.elem "flakes" on.settings.experimental-features;
    "on, min-free is below max-free" = on.settings.min-free < on.settings.max-free;
    "a consumer's nix.gc.automatic = false wins" = !consumer.gc.automatic;
    "off leaves the options at their defaults" =
      !off.gc.automatic && !off.optimise.automatic && off.settings.experimental-features == [ ] && off.settings.min-free == 0 && off.settings.max-free == 0 && off.gc.options == "";
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "nix" { } (
  if failed == [ ] then "echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} cases"} | tee $out"
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
