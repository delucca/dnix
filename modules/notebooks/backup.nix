{ config, lib, pkgs, ... }:

let
  cfg = config.dnix.notebooks;
  backup = cfg.backup;
  home = config.home.homeDirectory;
  name = "notebooks-backup";
  logFile = "${home}/.local/log/${name}.log";
  pruneStamp = "${config.xdg.stateHome}/${name}/last-prune";
  find = "${pkgs.findutils}/bin/find";
  root = lib.escapeShellArg cfg.root;
  notebooks = "${find} ${root} -name notebook.org -not -path '*/node_modules/*'";
  extra = lib.escapeShellArgs backup.extraPaths;
  flags = "--quiet --skip-if-unchanged --host \"$host\" --group-by host";

  credentials = pkgs.writeText "${name}-env" (lib.concatStrings
    (lib.mapAttrsToList (var: cmd: "${var}=\"$(${cmd})\"\n") backup.credentialCommands));

  run = pkgs.writeShellScript name ''
    set -euo pipefail
    printf '%(%F %T)T start\n' -1
    ${lib.optionalString (backup.extraPaths != [ ]) ''
      for path in ${extra}; do
        [ -e "$path" ] || { echo "$path does not exist; nothing was backed up" >&2; exit 1; }
      done
    ''}
    ${lib.optionalString cfg.enable ''
      [ -d ${root} ] || { echo ${root} "is not a folder; nothing was backed up" >&2; exit 1; }
      found="$(${notebooks} -print -quit 2>/dev/null || true)"
      ${lib.optionalString (backup.extraPaths == [ ]) ''
        [ -n "$found" ] || { echo "no notebook.org under "${root}" and no extraPaths: nothing to back up" >&2; exit 1; }
      ''}
    ''}
    host="$(/bin/hostname -s)"
    rc=0
    restic-notebooks cat config >/dev/null || rc=$?
    ${lib.optionalString backup.autoInit ''
      # restic exits 10 only when the repository does not exist
      if [ "$rc" -eq 10 ]; then
        restic-notebooks init
        rc=0
      fi
    ''}
    if [ "$rc" -ne 0 ]; then
      exit "$rc"
    fi
    ${if cfg.enable then ''
      if [ -n "$found" ]; then
        ${notebooks} -print0 \
          | restic-notebooks backup ${flags} --files-from-raw /dev/stdin ${extra}
      else
        restic-notebooks backup ${flags} ${extra}
      fi
    '' else ''
      restic-notebooks backup ${flags} ${extra}
    ''}
    restic-notebooks forget --quiet --host "$host" --group-by host \
      --keep-hourly 48 --keep-daily 30 --keep-monthly 12
    if [ -z "$(${find} ${lib.escapeShellArg pruneStamp} -mmin -1440 2>/dev/null)" ]; then
      restic-notebooks prune --quiet
      mkdir -p ${lib.escapeShellArg (dirOf pruneStamp)}
      touch ${lib.escapeShellArg pruneStamp}
    fi
    printf '%(%F %T)T done\n' -1
  '';
in
{
  options.dnix.notebooks.backup = {
    enable = lib.mkEnableOption "hourly restic snapshots of every notebook.org under the root, when dnix.notebooks.enable is on, and of extraPaths";
    repository = lib.mkOption {
      type = lib.types.str;
      example = "s3:s3.amazonaws.com/my-bucket/notebooks";
    };
    passwordCommand = lib.mkOption {
      type = lib.types.str;
      example = "cat ~/.config/restic/password";
    };
    credentialCommands = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = { };
      example = { AWS_ACCESS_KEY_ID = "pass show restic/key-id"; AWS_SECRET_ACCESS_KEY = "pass show restic/secret"; };
    };
    extraPaths = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      description = "Paths backed up with the notebooks, or alone when dnix.notebooks.enable is off. Each must exist, or the run stops.";
    };
    autoInit = lib.mkOption {
      type = lib.types.bool;
      default = true;
    };
  };

  config = lib.mkIf backup.enable {
    assertions = [
      {
        assertion = pkgs.stdenv.hostPlatform.isDarwin;
        message = "dnix.notebooks.backup schedules through launchd, so it needs a darwin host";
      }
      {
        assertion = cfg.enable || backup.extraPaths != [ ];
        message = "dnix.notebooks.backup has nothing to back up: enable dnix.notebooks or set extraPaths.";
      }
    ];

    services.restic = {
      enable = true;
      backups.notebooks = {
        inherit (backup) repository passwordCommand;
        environmentFile = lib.mkIf (backup.credentialCommands != { }) "${credentials}";
      };
    };

    home.activation.notebooksBackupLogDir =
      lib.hm.dag.entryBetween [ "setupLaunchAgents" ] [ "writeBoundary" ] ''
        run mkdir -p "${home}/.local/log"
      '';

    launchd.agents.${name} = {
      enable = true;
      config = {
        ProgramArguments = [ "${run}" ];
        EnvironmentVariables.PATH = "${config.home.profileDirectory}/bin:/usr/bin:/bin";
        StartInterval = 3600;
        RunAtLoad = true;
        StandardOutPath = logFile;
        StandardErrorPath = logFile;
      };
    };
  };
}
