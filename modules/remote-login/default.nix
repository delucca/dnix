{ config, lib, ... }:

let
  cfg = config.dnix.remoteLogin;

  keyOptions = {
    options = {
      key = lib.mkOption {
        type = lib.types.str;
        description = "The public key, its type and key, as in `authorized_keys`.";
      };
      from = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "The addresses the key may log in from, as `authorized_keys` takes them in `from=`. Null lets it in from anywhere.";
      };
    };
  };

  line = k: lib.optionalString (k.from != null) ''from="${k.from}" '' + k.key;
in
{
  options.dnix.remoteLogin = {
    enable = lib.mkEnableOption "Remote Login: sshd on, by key only, for the listed accounts alone";
    users = lib.mkOption {
      type = lib.types.attrsOf (lib.types.listOf (lib.types.submodule keyOptions));
      default = { };
      description = "Accounts that may log in, each with the keys it accepts.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = cfg.users != { };
      message = "dnix.remoteLogin: list at least one account in users.";
    }];

    services.openssh.enable = true;

    users.users = lib.mapAttrs (_: keys: { openssh.authorizedKeys.keys = map line keys; }) cfg.users;

    # sshd keeps the first value it reads, and macOS's sshd_config includes this folder before its own
    # settings, in name order: 050 sorts ahead of nix-darwin's 100-nix-darwin.conf.
    environment.etc."ssh/sshd_config.d/050-dnix-remote-login.conf".text = ''
      PasswordAuthentication no
      KbdInteractiveAuthentication no
      PermitRootLogin no
      AllowUsers ${toString (lib.attrNames cfg.users)}
    '';
  };
}
