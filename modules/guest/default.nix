{ config, lib, modulesPath, ... }:

let
  cfg = config.dnix.guest;
in
{
  imports = [ "${modulesPath}/virtualisation/proxmox-lxc.nix" ];

  options.dnix.guest = {
    node = lib.mkOption {
      type = lib.types.str;
      description = "Name of the Proxmox node the container runs on. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    vmid = lib.mkOption {
      type = lib.types.int;
      description = "Id the container has in Proxmox. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    cores = lib.mkOption {
      type = lib.types.int;
      default = 1;
      description = "Number of CPU cores the container gets. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    memory = lib.mkOption {
      type = lib.types.int;
      default = 1024;
      description = "Memory of the container. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    swap = lib.mkOption {
      type = lib.types.int;
      default = 512;
      description = "Swap of the container. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    rootfs = lib.mkOption {
      type = lib.types.str;
      default = "local-lvm:8";
      description = "Storage and size of the container's root volume. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    mounts = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      description = "Extra mount points of the container. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    devices = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      description = "Host devices passed through to the container. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    idmap = lib.mkOption {
      type = lib.types.listOf (lib.types.strMatching "[ug] [0-9]+ [0-9]+ [0-9]+");
      default = [ ];
      description = "Extra `lxc.idmap` values, such as `u 65536 400000 65536`, added to the map the node gives a container by default.";
    };
    hwaddr = lib.mkOption {
      type = lib.types.str;
      description = "MAC address of the container's `eth0`. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    description = lib.mkOption {
      type = lib.types.str;
      default = "";
      description = "Text shown as the container's description in Proxmox. Held for the consumer's deploy tooling; dnix reads none of it.";
    };
    adminUser = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Name of a normal user in `wheel` with passwordless sudo and the authorized keys; none when null.";
    };
    workUser = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "A user without sudo, for work the admin user must not run. Its user services keep running while it is logged out.";
    };
    authorizedKeyFiles = lib.mkOption {
      type = lib.types.listOf lib.types.path;
      default = [ ];
      description = "Public key files that may log in as root and as the admin and work users.";
    };
  };

  config = {
    nixpkgs.hostPlatform = "x86_64-linux";
    nix.settings = {
      experimental-features = [ "nix-command" "flakes" ];
      min-free = lib.mkDefault (1024 * 1024 * 1024);
      max-free = lib.mkDefault (3 * 1024 * 1024 * 1024);
    };
    nix.gc = {
      automatic = true;
      dates = lib.mkDefault "weekly";
      options = lib.mkDefault "--delete-older-than 14d";
    };
    # nixpkgs' container profile sets this false at mkDefault for a store shared with the host; an LXC
    # has its own. 900 beats that default and still yields to a consumer's plain value.
    nix.optimise = {
      automatic = lib.mkOverride 900 true;
      dates = lib.mkDefault [ "Mon 01:00" ];
      randomizedDelaySec = lib.mkDefault "0";
    };

    services.openssh = {
      enable = true;
      settings.PasswordAuthentication = false;
    };

    users.users = {
      root.openssh.authorizedKeys.keyFiles = cfg.authorizedKeyFiles;
    } // lib.optionalAttrs (cfg.adminUser != null) {
      ${cfg.adminUser} = {
        isNormalUser = true;
        extraGroups = [ "wheel" ];
        openssh.authorizedKeys.keyFiles = cfg.authorizedKeyFiles;
      };
    } // lib.optionalAttrs (cfg.workUser != null) {
      ${cfg.workUser} = {
        isNormalUser = true;
        linger = true;
        openssh.authorizedKeys.keyFiles = cfg.authorizedKeyFiles;
      };
    };
    assertions = [{
      assertion = cfg.workUser == null || !(lib.elem "wheel" config.users.users.${cfg.workUser}.extraGroups || lib.elem cfg.workUser config.users.groups.wheel.members);
      message = "dnix.guest.workUser: '${toString cfg.workUser}' is in wheel, which has passwordless sudo.";
    }];
    security.sudo.wheelNeedsPassword = false;

    proxmoxLXC = {
      enable = true;
      manageHostName = true;
    };
    networking.interfaces.eth0.useDHCP = true;
    # The IPv6 router advertisement lands first, and network-online would
    # otherwise fire before the DHCPv4 lease that carries the route out.
    systemd.network.networks."40-eth0".linkConfig.RequiredFamilyForOnline = "ipv4";

    system.stateVersion = "26.05";
  };
}
