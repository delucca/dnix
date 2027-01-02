{ pkgs }:

let
  inherit (pkgs) lib;
  message = builtins.toJSON {
    success = true;
    data = {
      messages = [{
        ChatJID = "15550100001@s.whatsapp.net";
        ChatName = "Ana Inventada";
        MsgID = "A1";
        SenderJID = "";
        SenderName = "me";
        Timestamp = "2026-01-15T12:00:00Z";
        FromMe = true;
        Text = "oi";
        MediaType = "";
        MediaCaption = "";
        Filename = "";
        ReactionToID = "";
        Edited = false;
      }];
      page.has_more = false;
    };
  };
  wacli = pkgs.writeShellScriptBin "wacli" "echo ${lib.escapeShellArg message}";
  source = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [ ./export.py ./test_export.py ../conversation-export/conversation_file.py ../conversation-export/redact.py ];
  };

  eval = settings: (lib.evalModules {
    modules = [
      ./default.nix
      {
        options = {
          assertions = lib.mkOption { type = lib.types.listOf lib.types.anything; default = [ ]; };
          systemd.services = lib.mkOption { type = lib.types.attrsOf lib.types.anything; default = { }; };
          systemd.timers = lib.mkOption { type = lib.types.attrsOf lib.types.anything; default = { }; };
          users.groups = lib.mkOption { type = lib.types.attrsOf lib.types.anything; default = { }; };
          time.timeZone = lib.mkOption { type = lib.types.nullOr lib.types.str; default = null; };
        };
        config._module.args = { inherit pkgs; };
      }
      { dnix.whatsappExport = settings; }
    ];
  }).config;
  settings = {
    enable = true;
    inherit wacli;
    store = "/var/lib/wacli";
    user = "wacli";
    readers = [ "ana" ];
    me = "Sam O'Sample";
  };
  config = eval (settings // { timeZone = "America/Sao_Paulo"; });
  cfg = config.dnix.whatsappExport;
  service = config.systemd.services.whatsapp-export.serviceConfig;
  timer = config.systemd.timers.whatsapp-export;
  holds = assertions: lib.all (x: x.assertion) assertions;
in
assert service.User == "wacli" && service.Group == "whatsapp-export";
assert service.StateDirectory == "whatsapp-export" && service.StateDirectoryMode == "0750" && service.UMask == "0027";
assert service.PrivateNetwork && service.ProtectSystem == "strict" && !(service ? ReadWritePaths);
assert service.TimeoutStartSec == "10min" && service.LimitCORE == 0 && service.MemoryMax == "2G";
assert service.ExecStart == "${lib.getExe cfg.package} /var/lib/wacli /var/lib/whatsapp-export";
assert config.users.groups.whatsapp-export.members == [ "ana" ];
assert timer.wantedBy == [ "timers.target" ] && timer.timerConfig.OnCalendar == "*:0/15";
assert cfg.directory == "/var/lib/whatsapp-export" && holds config.assertions;
assert !(holds (eval settings).assertions);
assert (eval { }).systemd.services == { };
pkgs.runCommand "whatsapp-export" { nativeBuildInputs = [ pkgs.python3 ]; } ''
  set -euo pipefail
  python3 -I ${source}/whatsapp-export/test_export.py

  # The command as the unit runs it, but in folders of its own: its python finds the zone with no PYTHONTZPATH.
  mkdir store files
  date -u +%Y-%m-%dT%H:%M:%SZ > store/HEARTBEAT
  ${lib.getExe cfg.package} "$PWD/store" "$PWD/files"
  grep -F '"at":"2026-01-15T09:00:00-03:00","from":"Sam O'"'"'Sample","text":"oi"}' \
    files/15550100001@s.whatsapp.net.2026-01.bilbo-conversation.jsonl
  test -e files/.last-good-run

  touch $out
''
