{ config, lib, pkgs, ... }:

let
  cfg = config.dnix.slackExport;
  name = "slack-export";
  python = pkgs.python3.withPackages (ps: [ ps.websockets ]);
  source = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ./export.py
      ../ai/shared/lib/slack_web.py
      ../conversation-export/conversation_file.py
      ../conversation-export/redact.py
    ];
  };
  package = workspace: settings: pkgs.writeShellApplication {
    name = "${name}-${workspace}";
    text = ''
      exec ${python}/bin/python3 -I ${source}/slack-export/export.py ${lib.escapeShellArgs ([
        "--url" settings.url
        "--name" workspace
        "--start" cfg.start
        "--time-zone" (toString cfg.timeZone)
        "--chrome" cfg.chrome
      ] ++ lib.concatMap (id: [ "--ignore" id ]) settings.ignore)} "$@"
    '';
  };
  units = unit: lib.mapAttrs' (workspace: settings: lib.nameValuePair "${name}-${workspace}" (unit workspace settings)) cfg.workspaces;
in
{
  options.dnix.slackExport = {
    enable = lib.mkEnableOption "the export of Slack workspaces as bilbo conversation files";
    workspaces = lib.mkOption {
      type = lib.types.attrsOf (lib.types.submodule ({ name, ... }: {
        options = {
          url = lib.mkOption {
            type = lib.types.strMatching "https://[a-z0-9.-]+\\.slack\\.com/";
            description = "The workspace's address, a Grid's `https://<org>.enterprise.slack.com/`.";
          };
          ignore = lib.mkOption {
            type = lib.types.listOf (lib.types.strMatching "[CDG][A-Z0-9]{6,}");
            default = [ ];
            description = "The ids of the chats that are not exported.";
          };
          directory = lib.mkOption {
            type = lib.types.str;
            readOnly = true;
            default = "/var/lib/slack-export/${name}";
            description = "The folder of the exported files, for bilbo to follow.";
          };
        };
      }));
      default = { };
      description = "The workspaces, each exported by a unit of its own. A name is letters a to z, digits and `_`, and the names of its chats end with it.";
    };
    start = lib.mkOption {
      type = lib.types.strMatching "[0-9]{4}-[0-9]{2}-[0-9]{2}";
      description = "Messages sent before this day are left out, as `2027-01-31`.";
    };
    chrome = lib.mkOption {
      type = lib.types.str;
      default = "http://127.0.0.1:9222";
      description = "The debugger of the Chrome that is signed in to the workspaces.";
    };
    readers = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      description = "Users added to the group that may read the exported files.";
    };
    timeZone = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = config.time.timeZone;
      defaultText = lib.literalExpression "config.time.timeZone";
      description = "Time zone of the times and months in the files. It must be set.";
    };
    calendar = lib.mkOption {
      type = lib.types.str;
      default = "*-*-* 12,19:00:00";
      description = "When each export runs, as a systemd calendar expression.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = cfg.timeZone != null;
      message = "dnix.slackExport.timeZone is not set, and neither is time.timeZone.";
    }] ++ map (workspace: {
      assertion = builtins.match "[a-z0-9_]+" workspace != null;
      message = "dnix.slackExport.workspaces: the name ${workspace} may hold only a to z, digits and _.";
    }) (lib.attrNames cfg.workspaces);

    users.users.${name} = {
      isSystemUser = true;
      group = name;
    };
    users.groups.${name}.members = cfg.readers;

    systemd.services = units (workspace: settings: {
      description = "Export the ${workspace} Slack workspace as conversation files";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${lib.getExe (package workspace settings)} ${lib.escapeShellArg settings.directory}";
        TimeoutStartSec = "30min";
        # The export closes its tab when it is interrupted.
        KillSignal = "SIGINT";
        User = name;
        Group = name;
        StateDirectory = "${name}/${workspace}";
        StateDirectoryMode = "0750";
        UMask = "0027";
        Nice = 10;
        MemoryMax = "2G";
        LimitCORE = 0;
        NoNewPrivileges = true;
        CapabilityBoundingSet = "";
        # Chrome's debugger is on the loopback.
        RestrictAddressFamilies = "AF_UNIX AF_INET";
        PrivateTmp = true;
        PrivateDevices = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        ProtectProc = "invisible";
        ProcSubset = "pid";
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectKernelLogs = true;
        ProtectControlGroups = true;
        ProtectClock = true;
        ProtectHostname = true;
        RestrictNamespaces = true;
        RestrictRealtime = true;
        RestrictSUIDSGID = true;
        LockPersonality = true;
        RemoveIPC = true;
        SystemCallArchitectures = "native";
        SystemCallFilter = [ "@system-service" "~@privileged" ];
      };
    });

    systemd.timers = units (_: _: {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = cfg.calendar;
        Persistent = true;
      };
    });
  };
}
