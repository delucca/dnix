{ config, lib, pkgs, ... }:

let
  cfg = config.dnix.whatsappExport;
  name = "whatsapp-export";
  source = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [ ./export.py ../conversation-export/conversation_file.py ../conversation-export/redact.py ];
  };
  package = pkgs.writeShellApplication {
    inherit name;
    text = ''
      exec ${pkgs.python3}/bin/python3 -I ${source}/whatsapp-export/export.py ${lib.escapeShellArgs [
        "--wacli" (lib.getExe cfg.wacli)
        "--me" cfg.me
        "--time-zone" (toString cfg.timeZone)
      ]} "$@"
    '';
  };
in
{
  options.dnix.whatsappExport = {
    enable = lib.mkEnableOption "the export of wacli's WhatsApp archive as bilbo conversation files";
    wacli = lib.mkOption {
      type = lib.types.package;
      description = "The wacli package that reads the archive.";
    };
    store = lib.mkOption {
      type = lib.types.str;
      description = "Runtime path of wacli's store. The export only reads it. It cannot be under /home, which the unit does not see.";
    };
    user = lib.mkOption {
      type = lib.types.str;
      description = "The user that owns the store, which the export runs as. The module does not create it.";
    };
    readers = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      description = "Users added to the group that may read the exported files.";
    };
    me = lib.mkOption {
      type = lib.types.str;
      default = "me";
      description = "The author of the messages the account sent.";
    };
    timeZone = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = config.time.timeZone;
      defaultText = lib.literalExpression "config.time.timeZone";
      description = "Time zone of the times and months in the files. It must be set.";
    };
    calendar = lib.mkOption {
      type = lib.types.str;
      default = "*:0/15";
      description = "When the export runs, as a systemd calendar expression.";
    };
    directory = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "/var/lib/${name}";
      description = "The folder of the exported files, for bilbo to follow.";
    };
    package = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      default = package;
      description = "The `whatsapp-export` command with the settings above. Its arguments are the store and the folder.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = cfg.timeZone != null;
      message = "dnix.whatsappExport.timeZone is not set, and neither is time.timeZone.";
    }];

    users.groups.${name}.members = cfg.readers;

    systemd.services.${name} = {
      description = "Export the WhatsApp archive as conversation files";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${lib.getExe cfg.package} ${lib.escapeShellArgs [ cfg.store cfg.directory ]}";
        TimeoutStartSec = "10min";
        User = cfg.user;
        Group = name;
        # Never list wacli's own state here: systemd would give it to this unit's group.
        StateDirectory = name;
        StateDirectoryMode = "0750";
        UMask = "0027";
        Nice = 10;
        MemoryMax = "2G";
        LimitCORE = 0;
        NoNewPrivileges = true;
        CapabilityBoundingSet = "";
        PrivateNetwork = true;
        RestrictAddressFamilies = "AF_UNIX";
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
        # Not ~@resources: wacli is Go, which raises its descriptor limit at start with setrlimit.
        SystemCallFilter = [ "@system-service" "~@privileged" ];
      };
    };

    systemd.timers.${name} = {
      wantedBy = [ "timers.target" ];
      timerConfig.OnCalendar = cfg.calendar;
    };
  };
}
