{ pkgs, nixpkgs, home-manager }:

let
  lib = pkgs.lib;
  evaluateOn = platform: desktop: extra: (home-manager.lib.homeManagerConfiguration {
    pkgs = nixpkgs.legacyPackages.${platform};
    modules = [
      ./default.nix
      {
        home = { username = "person"; homeDirectory = "/home/person"; stateVersion = "26.05"; };
        dnix.desktop = desktop;
      }
      extra
    ];
  }).config;
  evaluate = evaluateOn "aarch64-darwin";

  on = evaluate { enable = true; } { };
  layered = evaluate { enable = true; capsLayer.enable = true; } { };
  linux = evaluateOn "x86_64-linux" { enable = true; capsLayer.enable = true; } { };
  off = evaluate { } { };
  oldNames = evaluate { enable = true; } {
    dnix.macApps.apps = [ nixpkgs.legacyPackages.aarch64-darwin.hello ];
    dnix.homeFolders = { create = [ "a" ]; hidden = [ "b" ]; icloudLinks = [ "c" ]; };
  };

  hasAgent = c: ((c.launchd or { }).agents or { }) ? chrome-devtools;
  names = c: map (p: p.name or "") c.home.packages;
  hasPackage = c: prefix: lib.any (lib.hasPrefix prefix) (names c);
  ghostty = c: lib.any (p: lib.hasPrefix "ghostty" (p.name or "")) c.dnix.desktop.macApps.apps;

  cases = {
    "on Darwin the chrome-devtools launchd agent has its label" =
      on.launchd.agents.chrome-devtools.config.Label == "com.chrome-devtools.browser";
    "on Darwin chrome_up and chrome_down are installed" = hasPackage on "chrome_up" && hasPackage on "chrome_down";
    "on Darwin the macApps and homeFolders activations exist" =
      on.home.activation ? macApps && on.home.activation ? homeFolders;
    "on Darwin ghostty is among the Mac apps and its config is installed" =
      ghostty on && on.xdg.configFile ? "ghostty/config";
    "a value set under an old name of macApps or homeFolders arrives under the new, beside ghostty" =
      lib.elem "hello" (map (p: p.pname or "") oldNames.dnix.desktop.macApps.apps)
      && ghostty oldNames
      && oldNames.dnix.desktop.homeFolders.create == [ "a" ]
      && oldNames.dnix.desktop.homeFolders.hidden == [ "b" ]
      && oldNames.dnix.desktop.homeFolders.icloudLinks == [ "c" ];
    "each old name of macApps and homeFolders warns that it was renamed" =
      lib.all (name: lib.any (lib.hasInfix "has been renamed to `dnix.desktop.${name}'") oldNames.warnings)
        [ "macApps.apps" "homeFolders.create" "homeFolders.hidden" "homeFolders.icloudLinks" ];
    "karabinerConfig exists only with capsLayer" =
      layered.home.activation ? karabinerConfig && !(on.home.activation ? karabinerConfig);
    "on Linux there are no launchd agent, Chrome scripts or Darwin activations" =
      !(hasAgent linux) && !(hasPackage linux "chrome_up") && !(hasPackage linux "chrome_down")
      && !(linux.home.activation ? macApps) && !(linux.home.activation ? homeFolders) && !(linux.home.activation ? karabinerConfig);
    "off sets nothing" =
      !(hasAgent off) && !(off.home.activation ? macApps) && !(off.home.activation ? homeFolders)
      && !(hasPackage off "chrome_up") && !off.programs.git.enable && !(off.xdg.configFile ? "ghostty/config");
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "desktop" { } (
  if failed == [ ] then "echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} cases"} | tee $out"
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
