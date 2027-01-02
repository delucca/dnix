{ pkgs }:

let
  inherit (pkgs) lib;
  source = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ./.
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
          systemd.tmpfiles.rules = lib.mkOption { type = lib.types.listOf lib.types.str; default = [ ]; };
          users.users = lib.mkOption { type = lib.types.attrsOf lib.types.anything; default = { }; };
          users.groups = lib.mkOption { type = lib.types.attrsOf lib.types.anything; default = { }; };
          time.timeZone = lib.mkOption { type = lib.types.nullOr lib.types.str; default = null; };
        };
        config._module.args = { inherit pkgs; };
      }
      { dnix.emailExport = settings; }
    ];
  }).config;
  home = {
    host = "imap.example.com";
    user = "sam@example.com";
    passwordFile = "/run/secrets/email-home";
    folders = [ "\\All" ];
  };
  settings = {
    enable = true;
    me = "Sam O'Sample";
    group = "users";
    accounts = {
      inherit home;
      work = home // { user = "sam@work.example"; folders = [ "INBOX" "\\Sent" "Sent Messages" ]; };
    };
  };
  config = eval (settings // { timeZone = "America/Sao_Paulo"; });
  cfg = config.dnix.emailExport;
  unit = config.systemd.services.email-export-home;
  service = unit.serviceConfig;
  timer = config.systemd.timers.email-export-work;
  holds = given: lib.all (x: x.assertion) (eval (given // { timeZone = "Europe/Lisbon"; })).assertions;
  named = account: holds (settings // { accounts.${account} = home; });
in
{
  email-export =
    assert lib.attrNames config.systemd.services == [ "email-export-home" "email-export-work" ];
    assert lib.attrNames config.systemd.timers == [ "email-export-home" "email-export-work" ];
    assert service.User == "email-export" && service.Group == "email-export" && service.UMask == "0027";
    assert service.ProtectSystem == "strict" && service.ReadWritePaths == [ "/var/lib/email-export/home" ];
    assert !(service ? StateDirectory) && !(service ? PrivateNetwork);
    assert service.RestrictAddressFamilies == "AF_UNIX AF_INET AF_INET6";
    assert service.TimeoutStartSec == "1h" && service.LimitCORE == 0;
    assert service.MemoryMax == "1G" && service.LimitDATA == "768M";
    assert service.LoadCredential == "password:/run/secrets/email-home";
    assert service.ExecStart == "${lib.getExe cfg.package} home /var/lib/email-export/home";
    assert unit.environment.EMAIL_EXPORT_FOLDERS == builtins.toJSON [ "\\All" ];
    assert unit.environment.EMAIL_EXPORT_ADDRESSES == builtins.toJSON [ "sam@example.com" "sam@work.example" ];
    assert config.systemd.tmpfiles.rules == [
      "d /var/lib/email-export 0755 root root -"
      "d /var/lib/email-export/home 2750 email-export users -"
      "d /var/lib/email-export/work 2750 email-export users -"
    ];
    assert config.users.users.email-export.isSystemUser && config.users.groups ? email-export;
    assert timer.wantedBy == [ "timers.target" ] && timer.timerConfig.OnCalendar == "*:0/15";
    assert cfg.directory == "/var/lib/email-export" && lib.all (x: x.assertion) config.assertions;
    assert !(lib.all (x: x.assertion) (eval settings).assertions);
    assert named "work-mail" && named (lib.concatStrings (lib.replicate 26 "a"));
    assert !(named (lib.concatStrings (lib.replicate 27 "a"))) && !(named "Home") && !(named "a_b");
    assert !(holds (settings // { accounts.home = home // { folders = [ ]; }; }));
    assert (eval { }).systemd.services == { } && (eval { }).users.users == { };
    pkgs.runCommand "email-export" {
      nativeBuildInputs = [ pkgs.python3 pkgs.openssl ];
      environment = builtins.toJSON unit.environment;
      command = lib.getExe cfg.package;
      __darwinAllowLocalNetworking = true;
    } ''
      set -euo pipefail
      # The command as the unit runs it, but against a server and a folder of its own: its python finds the zone
      # with no PYTHONTZPATH, and its script finds the filter.
      cat > run.py <<'EOF'
      import json, os, subprocess, sys
      from datetime import datetime, timezone
      from pathlib import Path

      sys.path.insert(0, "${source}/email-export")
      import fake_imap

      here = Path.cwd()
      cert, key = fake_imap.certificate(here, "localhost")
      account = fake_imap.Account("invented", gmail=True, folders={"[Gmail]/All Mail": ["\\All"]})
      account.add(
          "[Gmail]/All Mail",
          b"Message-ID: <a@x>\r\nFrom: Ana <ana@example.org>\r\nSubject: Oi\r\n\r\ntudo bem por ai?\r\n",
          at=datetime(2026, 1, 15, 12, tzinfo=timezone.utc),
          labels=["\\Sent"],
      )
      server = fake_imap.Server(cert, key, {"sam@example.com": account})
      server.start()
      (here / "password").write_text("invented\n")
      (here / "files").mkdir()
      unit = json.loads(os.environ["environment"])
      # Nixpkgs' OpenSSL reads this one first, and a Nix build sets it to no file.
      del os.environ["NIX_SSL_CERT_FILE"]
      subprocess.run([os.environ["command"], "home", str(here / "files")], check=True, env={
          **os.environ, **unit,
          "EMAIL_EXPORT_HOST": "localhost", "EMAIL_EXPORT_PORT": str(server.port),
          "CREDENTIALS_DIRECTORY": str(here), "SSL_CERT_FILE": str(cert),
      })
      assert server.violations == []
      EOF
      python3 -I run.py
      grep -F '"at":"2026-01-15T09:00:00-03:00","from":"Sam O'"'"'Sample","text":"Oi\ntudo bem por ai?"}' files/*.bilbo-conversation.jsonl
      test -e files/.last-good-run

      touch $out
    '';

  email-export-message = pkgs.runCommand "email-export-message" { nativeBuildInputs = [ pkgs.python3 ]; } ''
    python3 -I ${source}/email-export/test_message.py
    touch $out
  '';

  email-export-run = pkgs.runCommand "email-export-run" {
    nativeBuildInputs = [ pkgs.python3 pkgs.openssl ];
    __darwinAllowLocalNetworking = true;
  } ''
    set -euo pipefail
    python3 -I ${source}/email-export/test_mailbox.py > mailbox.log 2>&1 &
    mailbox=$!
    python3 -I ${source}/email-export/test_export.py
    wait $mailbox || { cat mailbox.log; exit 1; }
    touch $out
  '';
}
