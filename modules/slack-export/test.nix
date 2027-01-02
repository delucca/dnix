{ pkgs }:

let
  inherit (pkgs) lib;
  source = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ./export.py
      ./test_export.py
      ../ai/shared/lib/slack_web.py
      ../conversation-export/conversation_file.py
      ../conversation-export/redact.py
    ];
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
          users.users = lib.mkOption { type = lib.types.attrsOf lib.types.anything; default = { }; };
          time.timeZone = lib.mkOption { type = lib.types.nullOr lib.types.str; default = null; };
        };
        config._module.args = { inherit pkgs; };
      }
      { dnix.slackExport = settings; }
    ];
  }).config;
  settings = {
    enable = true;
    start = "2026-01-01";
    timeZone = "America/Sao_Paulo";
    readers = [ "ana" ];
    workspaces = {
      acme = { url = "https://acme.enterprise.slack.com/"; ignore = [ "C0RAND01" "D0ANA001" ]; };
      beta_2 = { url = "https://beta.slack.com/"; };
    };
  };
  config = eval settings;
  cfg = config.dnix.slackExport;
  acme = config.systemd.services.slack-export-acme.serviceConfig;
  beta = config.systemd.services.slack-export-beta_2.serviceConfig;
  timer = config.systemd.timers.slack-export-acme;
  exe = service: lib.head (lib.splitString " " service.ExecStart);
  holds = assertions: lib.all (x: x.assertion) assertions;
  evaluates = changed: (builtins.tryEval (builtins.seq (eval changed).systemd.services.slack-export-acme.serviceConfig.ExecStart true)).success;
in
assert lib.attrNames config.systemd.services == [ "slack-export-acme" "slack-export-beta_2" ];
assert lib.attrNames config.systemd.timers == [ "slack-export-acme" "slack-export-beta_2" ];
assert cfg.workspaces.acme.directory == "/var/lib/slack-export/acme" && cfg.workspaces.beta_2.directory == "/var/lib/slack-export/beta_2";
assert acme.ExecStart == "${exe acme} /var/lib/slack-export/acme" && beta.ExecStart == "${exe beta} /var/lib/slack-export/beta_2";
assert acme.StateDirectory == "slack-export/acme" && beta.StateDirectory == "slack-export/beta_2";
assert acme.User == "slack-export" && acme.Group == "slack-export" && acme.StateDirectoryMode == "0750" && acme.UMask == "0027";
assert acme.Type == "oneshot" && acme.TimeoutStartSec == "30min" && acme.KillSignal == "SIGINT";
assert acme.RestrictAddressFamilies == "AF_UNIX AF_INET" && !(acme ? PrivateNetwork) && acme.ProtectSystem == "strict" && acme.ProtectHome;
assert config.users.users.slack-export.isSystemUser && config.users.users.slack-export.group == "slack-export";
assert config.users.groups.slack-export.members == [ "ana" ];
assert timer.wantedBy == [ "timers.target" ] && timer.timerConfig == { OnCalendar = "*-*-* 12,19:00:00"; Persistent = true; };
assert holds config.assertions;
assert !(holds (eval (removeAttrs settings [ "timeZone" ])).assertions);
assert !(holds (eval (settings // { workspaces."Acme-1".url = "https://acme.slack.com/"; })).assertions);
assert evaluates settings;
assert !(evaluates (removeAttrs settings [ "start" ]));
assert !(evaluates (settings // { start = "yesterday"; }));
assert !(evaluates (lib.recursiveUpdate settings { workspaces.acme.ignore = [ "random" ]; }));
assert !(evaluates (lib.recursiveUpdate settings { workspaces.acme.url = "https://example.org/"; }));
assert (eval { }).systemd.services == { } && (eval { }).systemd.timers == { };
assert (eval { }).users.users == { } && (eval { }).users.groups == { };
pkgs.runCommand "slack-export" { __darwinAllowLocalNetworking = true; } ''
  set -euo pipefail

  # Each unit's command carries its own settings and only its own ignore list.
  grep -F -- '--url https://acme.enterprise.slack.com/ --name acme --start 2026-01-01 --time-zone America/Sao_Paulo --chrome http://127.0.0.1:9222 --ignore C0RAND01 --ignore D0ANA001' ${exe acme}
  grep -F -- '--url https://beta.slack.com/ --name beta_2 ' ${exe beta}
  ! grep -F -- --ignore ${exe beta}

  # The tests and the command run with the unit's own python, which has to import websockets.
  python=$(grep -o '/nix/store/[^ ]*/bin/python3' ${exe acme})
  "$python" -I -c 'import websockets.sync.client'
  SLACK_EXPORT_COMMAND=${exe acme} "$python" -I ${source}/slack-export/test_export.py

  touch $out
''
