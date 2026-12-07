{ pkgs, home-manager }:

let
  lib = pkgs.lib;
  home = frozen: (home-manager.lib.homeManagerConfiguration {
    inherit pkgs;
    modules = [
      ./default.nix
      {
        home = { username = "person"; homeDirectory = "/home/person"; stateVersion = "26.05"; };
        dnix.notebooks = {
          enable = true;
          inherit frozen;
          backup = { enable = true; repository = "/backups/notebooks"; passwordCommand = "cat /run/restic-password"; };
        };
      }
    ];
  }).config;

  off = home false;
  on = home true;
  agents = c: c.home.file."Notebooks/AGENTS.md".source;
  linksToAgents = c: "${c.home.file."Notebooks/CLAUDE.md".source}" == "${c.lib.file.mkOutOfStoreSymlink "/home/person/Notebooks/AGENTS.md"}";
  text = lib.toLower (builtins.readFile (agents on));
  backup = c: builtins.toJSON { inherit (c.launchd) agents; inherit (c.services.restic) backups; };

  cases = {
    "with the switch off, AGENTS.md is today's rules" = agents off == ./AGENTS.md && linksToAgents off;
    "with the switch on, AGENTS.md is the frozen text and CLAUDE.md still links to it" = agents on == ./FROZEN.md && linksToAgents on;
    "the frozen text asks for nothing to be written and names ~/Work" = lib.hasInfix "write nothing" text && lib.hasInfix "~/work" text;
    "the frozen text keeps a notebook's notes/ and library/ folders unread" =
      lib.hasInfix "a `notes/` or `library/` folder left in a notebook is frozen: never read, search or write it." text;
    "the backup is the same both ways" = off.launchd.agents ? notebooks-backup && backup off == backup on;
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "notebooks" { } (
  if failed == [ ] then "echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} cases"} | tee $out"
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
