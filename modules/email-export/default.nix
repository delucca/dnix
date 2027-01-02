{ config, lib, pkgs, ... }:

let
  cfg = config.dnix.emailExport;
  name = "email-export";
  # The script finds the shared files beside its own folder, so all keep their place.
  source = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ./export.py
      ./mailbox.py
      ./message.py
      ../conversation-export/conversation_file.py
      ../conversation-export/redact.py
    ];
  };
  package = pkgs.writeShellApplication {
    inherit name;
    text = ''
      exec ${pkgs.python3}/bin/python3 -I ${source}/email-export/export.py "$@"
    '';
  };
  account = lib.types.submodule {
    options = {
      host = lib.mkOption {
        type = lib.types.str;
        description = "The IMAP server, reached over TLS.";
      };
      port = lib.mkOption {
        type = lib.types.port;
        default = 993;
        description = "The server's port.";
      };
      user = lib.mkOption {
        type = lib.types.str;
        description = "The address that signs in.";
      };
      passwordFile = lib.mkOption {
        type = lib.types.str;
        description = "Runtime path of the file with the password, given to the unit through `LoadCredential`.";
      };
      folders = lib.mkOption {
        type = lib.types.listOf lib.types.str;
        description = "The folders to export, by name, or by special-use flag such as `\\All` or `\\Sent`.";
      };
    };
  };
  # Every account's address, so that mail that only claims to come from one of them says so.
  addresses = builtins.toJSON (lib.mapAttrsToList (_: one: one.user) cfg.accounts);
  service = account: one: {
    description = "Export the mailbox ${account} as conversation files";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    # Not on the command line, which other users can read.
    environment = {
      EMAIL_EXPORT_HOST = one.host;
      EMAIL_EXPORT_PORT = toString one.port;
      EMAIL_EXPORT_USER = one.user;
      EMAIL_EXPORT_FOLDERS = builtins.toJSON one.folders;
      EMAIL_EXPORT_ADDRESSES = addresses;
      EMAIL_EXPORT_ME = cfg.me;
      EMAIL_EXPORT_TIME_ZONE = toString cfg.timeZone;
      SSL_CERT_FILE = "/etc/ssl/certs/ca-certificates.crt";
    };
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${lib.getExe cfg.package} ${lib.escapeShellArgs [ account "${cfg.directory}/${account}" ]}";
      LoadCredential = "password:${one.passwordFile}";
      TimeoutStartSec = "1h";
      User = name;
      Group = name;
      # Not StateDirectory, which would take the folder back from the readers' group.
      ReadWritePaths = [ "${cfg.directory}/${account}" ];
      UMask = "0027";
      Nice = 10;
      MemoryMax = "1G";
      # Below MemoryMax, so that one huge message raises in the script instead of killing it.
      LimitDATA = "768M";
      LimitCORE = 0;
      NoNewPrivileges = true;
      CapabilityBoundingSet = "";
      RestrictAddressFamilies = "AF_UNIX AF_INET AF_INET6";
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
  };
  units = f: lib.mapAttrs' (account: one: lib.nameValuePair "${name}-${account}" (f account one)) cfg.accounts;
in
{
  options.dnix.emailExport = {
    enable = lib.mkEnableOption "the export of mailboxes over IMAP as bilbo conversation files";
    accounts = lib.mkOption {
      type = lib.types.attrsOf account;
      default = { };
      description = "The mailboxes, each with its own unit, folder and password. A renamed one exports its whole mailbox again.";
    };
    me = lib.mkOption {
      type = lib.types.str;
      default = "me";
      description = "The author of the messages the accounts sent.";
    };
    group = lib.mkOption {
      type = lib.types.str;
      default = name;
      description = "The group of the exported folders, whose members read them. Files already written keep their group when this changes.";
    };
    timeZone = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = config.time.timeZone;
      defaultText = lib.literalExpression "config.time.timeZone";
      description = "Time zone of the times in the files. It must be set.";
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
      description = "The folder that holds one folder of conversation files per account, for bilbo to follow.";
    };
    package = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      default = package;
      description = "The `email-export` command. Its arguments are an account's name and folder, and it reads the rest from the environment of the account's unit.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = cfg.timeZone != null;
      message = "dnix.emailExport.timeZone is not set, and neither is time.timeZone.";
    }] ++ lib.concatLists (lib.mapAttrsToList (account: one: [
      {
        # The user name of a unit's credentials and logs: systemd and useradd stop at 32 characters.
        assertion = builtins.match "[a-z0-9-]+" account != null && builtins.stringLength "email-${account}" <= 32;
        message = "dnix.emailExport.accounts.${account}: a name is at most 26 of a-z, 0-9 and -.";
      }
      {
        # With none listed, every exported message would look deleted.
        assertion = one.folders != [ ];
        message = "dnix.emailExport.accounts.${account}.folders is empty.";
      }
    ]) cfg.accounts);

    users.users.${name} = {
      isSystemUser = true;
      group = name;
    };
    users.groups.${name} = { };

    # setgid, so that the files take the readers' group from the folder and the unit is not in it.
    systemd.tmpfiles.rules = [ "d ${cfg.directory} 0755 root root -" ]
      ++ map (account: "d ${cfg.directory}/${account} 2750 ${name} ${cfg.group} -") (lib.attrNames cfg.accounts);

    systemd.services = units service;

    systemd.timers = units (_: _: {
      wantedBy = [ "timers.target" ];
      timerConfig.OnCalendar = cfg.calendar;
    });
  };
}
