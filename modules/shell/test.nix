{ pkgs, nixpkgs, home-manager }:

let
  lib = pkgs.lib;
  evaluate = extra: (home-manager.lib.homeManagerConfiguration {
    inherit pkgs;
    modules = [
      ./default.nix
      {
        home = { username = "person"; homeDirectory = "/Users/person"; stateVersion = "26.05"; };
      }
      extra
    ];
  }).config;

  on = evaluate { dnix.shell.enable = true; };
  off = evaluate { };
  overridden = evaluate { dnix.shell.enable = true; programs.starship.settings.add_newline = false; };

  cases = {
    "the module evaluates to an activation package" =
      lib.isString (builtins.unsafeDiscardStringContext on.home.activationPackage.drvPath);
    "a consumer's starship setting wins over the shipped one" =
      on.programs.starship.settings.add_newline && !overridden.programs.starship.settings.add_newline;
    "zoxide's own zsh hook is off" = !on.programs.zoxide.enableZshIntegration;
    "with the module off zsh is not enabled" = !off.programs.zsh.enable;
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "shell" { } (
  if failed == [ ] then "echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} cases"} | tee $out"
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
