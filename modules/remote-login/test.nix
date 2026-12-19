{ pkgs }:

let
  inherit (pkgs) lib;
  standIn = {
    options = {
      assertions = lib.mkOption { type = lib.types.listOf lib.types.attrs; default = [ ]; };
      services.openssh.enable = lib.mkOption { type = lib.types.bool; default = false; };
      users.users = lib.mkOption {
        type = lib.types.attrsOf (lib.types.submodule {
          options.openssh.authorizedKeys.keys = lib.mkOption { type = lib.types.listOf lib.types.str; default = [ ]; };
        });
        default = { };
      };
      environment.etc = lib.mkOption {
        type = lib.types.attrsOf (lib.types.submodule { options.text = lib.mkOption { type = lib.types.lines; }; });
        default = { };
      };
    };
  };
  eval = remoteLogin: (lib.evalModules {
    modules = [ ./default.nix standIn { dnix.remoteLogin = remoteLogin; } ];
  }).config;

  file = "ssh/sshd_config.d/050-dnix-remote-login.conf";
  key = "ssh-ed25519 AAAA";
  on = eval {
    enable = true;
    users = {
      alice = [ { key = key; from = "10.0.0.0/8"; } ];
      bob = [ { inherit key; } ];
    };
  };
  none = eval { enable = true; };
  off = eval { };
  text = on.environment.etc.${file}.text;

  cases = {
    "sshd takes keys only and refuses root" =
      lib.all (l: lib.elem l (lib.splitString "\n" text)) [
        "PasswordAuthentication no"
        "KbdInteractiveAuthentication no"
        "PermitRootLogin no"
      ];
    "only the listed accounts may log in" = lib.elem "AllowUsers alice bob" (lib.splitString "\n" text);
    "a key with from renders it before the key" = on.users.users.alice.openssh.authorizedKeys.keys == [ ''from="10.0.0.0/8" ${key}'' ];
    "a key without from is the key alone" = on.users.users.bob.openssh.authorizedKeys.keys == [ key ];
    "no account makes the assertion false" = lib.any (a: !a.assertion) none.assertions;
    "with accounts the assertion holds" = lib.all (a: a.assertion) on.assertions;
    "off writes no file" = !(off.environment.etc ? ${file}) && !off.services.openssh.enable;
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
in
pkgs.runCommand "remote-login" { } (
  if failed == [ ] then "echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} cases"} | tee $out"
  else "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
)
