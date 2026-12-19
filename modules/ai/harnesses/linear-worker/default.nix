# The worker's config.json belongs to the worker, which rewrites it and takes
# some keys only from the file, so every switch merges the declared keys in
# rather than owning it. The consumer installs the worker from the Linear app:
# until it is there the merge does nothing, and the next switch applies it.
{ config, lib, pkgs, ... }:

let
  ai = config.dnix.ai;
  cfg = ai.linearWorker;
  json = pkgs.formats.json { };
  home = config.home.homeDirectory;

  # The Linux worker honours an absolute XDG_DATA_HOME without a CR or LF, resolved as path.resolve does, so the path is made at switch time.
  workerPath =
    if pkgs.stdenv.hostPlatform.isDarwin
    then "worker=${lib.escapeShellArg "${home}/Applications/Linear Coding Worker.app/Contents/MacOS/linear-local-coding-worker"}"
    else ''
      data=''${XDG_DATA_HOME:-}
      case "$data" in
        /*) [ "$(printf %s "$data" | tr -d '\r\n')" = "$data" ] || data= ;;
        *) data= ;;
      esac
      if [ -n "$data" ]; then
        data=$(${pkgs.python3}/bin/python3 -I -c 'import os, sys; print("/" + os.path.normpath(sys.argv[1]).lstrip("/"))' "$data")
      else
        data=${lib.escapeShellArg "${home}/.local/share"}
      fi
      worker="$data/linear-coding-worker/linear-local-coding-worker"
    '';
  live = "${home}/.linear/local-coding-worker/config.json";
  declared = json.generate "linear-worker-settings.json" cfg.settings;
in
{
  options.dnix.ai.linearWorker = {
    enable = lib.mkEnableOption "the settings and instructions of Linear's coding worker, which starts Claude Code and Codex from Linear's Workbench. The consumer installs the worker from the Linear app";

    settings = lib.mkOption {
      inherit (json) type;
      default = { };
      description = "Keys merged into ~/.linear/local-coding-worker/config.json on every switch, once the worker is installed. A list replaces the worker's list.";
    };

    instructions = lib.mkOption {
      type = lib.types.nullOr lib.types.path;
      default = null;
      description = "The file installed as ~/.linear/AGENTS.md, which the worker adds to every session it starts; not written while null.";
    };
  };

  config = lib.mkIf (ai.enable && cfg.enable) {
    home.file.".linear/AGENTS.md" = lib.mkIf (cfg.instructions != null) { source = cfg.instructions; };

    warnings = lib.optional ai.protectLogin.enable "dnix.ai.linearWorker: protectLogin allows only managed MCP servers, which refuses the two servers the worker gives every session.";

    home.activation.linearWorkerSettings = lib.mkIf (cfg.settings != { }) (lib.hm.dag.entryAfter [ "writeBoundary" "linkGeneration" ] ''
      ${workerPath}
      run env PATH="${pkgs.jq}/bin:$PATH" ${pkgs.runtimeShell} ${./merge-settings.sh} ${pkgs.coreutils}/bin/timeout 20 ${pkgs.python3}/bin/python3 ${pkgs.flock}/bin/flock "$worker" ${lib.escapeShellArg live} ${declared} \
        || warnEcho "linear-worker: the settings were not merged -- see the line above, then re-run the switch."
    '');
  };
}
