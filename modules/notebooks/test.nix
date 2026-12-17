{ pkgs, home-manager }:

let
  lib = pkgs.lib;
  homeWith = { homeDirectory ? "/home/person", enable ? true, frozen ? false, extraPaths ? [ ] }: (home-manager.lib.homeManagerConfiguration {
    inherit pkgs;
    modules = [
      ./default.nix
      {
        home = { username = "person"; inherit homeDirectory; stateVersion = "26.05"; };
        dnix.notebooks = {
          inherit enable frozen;
          backup = { enable = true; repository = "/backups/notebooks"; passwordCommand = "cat /run/restic-password"; inherit extraPaths; };
        };
      }
    ];
  }).config;
  home = frozen: homeWith { inherit frozen; };

  off = home false;
  on = home true;
  agents = c: c.home.file."Notebooks/AGENTS.md".source;
  linksToAgents = c: "${c.home.file."Notebooks/CLAUDE.md".source}" == "${c.lib.file.mkOutOfStoreSymlink "/home/person/Notebooks/AGENTS.md"}";
  text = lib.toLower (builtins.readFile (agents on));
  backup = c: builtins.toJSON { inherit (c.launchd) agents; inherit (c.services.restic) backups; };

  extraOnly = homeWith { enable = false; extraPaths = [ "/extra" ]; };
  nothingToBackUp = !(builtins.tryEval ((homeWith { enable = false; }).launchd.agents ? notebooks-backup)).success;

  # xdg.stateHome sits under homeDirectory, so each executed case gets a home the build can write
  scratch = "/tmp/dnix-notebooks-check";
  standIn = pkgs.writeShellScriptBin "restic-notebooks" ''
    echo "$*" >> "$LOG"
    case " $* " in *" --files-from-raw "*) tr '\0' '\n' | sed 's/^/stdin: /' >> "$LOG" ;; esac
    [ "$1" != "''${FAIL:-}" ] || exit 1
  '';
  execute = { name, fail ? "", setup ? "", expect, ... }@args:
    let
      h = "${scratch}/${name}";
      c = homeWith (removeAttrs args [ "name" "fail" "setup" "expect" ] // { homeDirectory = h; });
      script = lib.head c.launchd.agents.notebooks-backup.config.ProgramArguments;
    in ''
      echo "case: ${name}"
      rm -rf ${h}; mkdir -p ${h}; : > $TMPDIR/log
      ${setup}
      rc=0
      LOG=$TMPDIR/log FAIL=${fail} PATH=${standIn}/bin:$PATH ${script} > $TMPDIR/out 2>&1 || rc=$?
      called() { cut -d' ' -f1 $TMPDIR/log | grep -qx "$1"; }
      ${lib.concatMapStrings (e: "${e} || { echo ${lib.escapeShellArg "failed: ${e}"}; cat $TMPDIR/out $TMPDIR/log; exit 1; }\n") expect}
    '';
  none = "! called backup && ! called forget && ! called prune";
  executed = [
    (rec {
      name = "extra-only";
      enable = false;
      extraPaths = [ "${scratch}/${name}/keep" ];
      setup = "mkdir ${scratch}/${name}/keep";
      expect = [
        "[ $rc -eq 0 ]"
        "[ \"$(tail -n1 $TMPDIR/out | cut -d' ' -f3)\" = done ]"
        "[ \"$(grep -c '^backup ' $TMPDIR/log)\" = 1 ]"
        "! grep -q -e --files-from-raw $TMPDIR/log"
        "grep -q '^backup .* ${scratch}/${name}/keep$' $TMPDIR/log"
        "called forget"
      ];
    })
    (rec {
      name = "root-absent";
      expect = [ "[ $rc -ne 0 ]" "grep -q ${name}/Notebooks $TMPDIR/out" none ];
    })
    (rec {
      name = "extra-missing";
      enable = false;
      extraPaths = [ "${scratch}/${name}/keep" "${scratch}/${name}/gone" ];
      setup = "mkdir ${scratch}/${name}/keep";
      expect = [ "[ $rc -ne 0 ]" "grep -q ${name}/gone $TMPDIR/out" none ];
    })
    (rec {
      name = "no-target";
      setup = "mkdir ${scratch}/${name}/Notebooks";
      expect = [ "[ $rc -ne 0 ]" "grep -q 'nothing to back up' $TMPDIR/out" none ];
    })
    (rec {
      name = "extra-without-notebook";
      extraPaths = [ "${scratch}/${name}/keep" ];
      setup = "mkdir -p ${scratch}/${name}/Notebooks ${scratch}/${name}/keep";
      expect = [
        "[ $rc -eq 0 ]"
        "[ \"$(tail -n1 $TMPDIR/out | cut -d' ' -f3)\" = done ]"
        "[ \"$(grep -c '^backup ' $TMPDIR/log)\" = 1 ]"
        "! grep -q -e --files-from-raw $TMPDIR/log"
        "grep -q '^backup .* ${scratch}/${name}/keep$' $TMPDIR/log"
        "called forget"
      ];
    })
    (rec {
      name = "backup-fails";
      enable = false;
      fail = "backup";
      extraPaths = [ "${scratch}/${name}/keep" ];
      setup = "mkdir ${scratch}/${name}/keep";
      expect = [ "[ $rc -ne 0 ]" "called backup" "! called forget" "! called prune" "! grep -q ' done$' $TMPDIR/out" ];
    })
    (rec {
      name = "node-modules";
      setup = "mkdir -p ${scratch}/${name}/Notebooks/a ${scratch}/${name}/Notebooks/b/node_modules/c && touch ${scratch}/${name}/Notebooks/a/notebook.org ${scratch}/${name}/Notebooks/b/node_modules/c/notebook.org";
      expect = [
        "[ $rc -eq 0 ]"
        "grep -qx 'stdin: ${scratch}/${name}/Notebooks/a/notebook.org' $TMPDIR/log"
        "! grep -q node_modules $TMPDIR/log"
        "called forget"
      ];
    })
  ];

  cases = {
    "with the switch off, AGENTS.md is today's rules" = agents off == ./AGENTS.md && linksToAgents off;
    "with the switch on, AGENTS.md is the frozen text and CLAUDE.md still links to it" = agents on == ./FROZEN.md && linksToAgents on;
    "the frozen text asks for nothing to be written and names ~/Work" = lib.hasInfix "write nothing" text && lib.hasInfix "~/work" text;
    "the frozen text keeps a notebook's notes/ and library/ folders unread" =
      lib.hasInfix "a `notes/` or `library/` folder left in a notebook is frozen: never read, search or write it." text;
    "with notebooks off, the backup stands and no notebook rules are written" =
      extraOnly.launchd.agents ? notebooks-backup && extraOnly.services.restic.backups ? notebooks
      && !(extraOnly.home.file ? "Notebooks/AGENTS.md") && !(extraOnly.home.file ? "Notebooks/CLAUDE.md");
    "with notebooks off and no extraPaths, the backup asserts" = nothingToBackUp;
    "the frozen text makes no layout claim" = !(lib.hasInfix "for each issue" text);
    "the backup is the same both ways" = off.launchd.agents ? notebooks-backup && backup off == backup on;
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "notebooks" { } (
  if failed == [ ] then ''
    set -e
    ${lib.concatMapStrings execute executed}
    echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases) + lib.length executed)} cases"} | tee $out
  ''
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
