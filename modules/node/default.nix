{ config, lib, pkgs, utils, ... }:

let
  cfg = config.dnix.node;
  inherit (lib) mkOption mkEnableOption mkIf types;

  haMqtt = lib.getExe config.dnix.observability.package;
  common = [ pkgs.coreutils pkgs.findutils pkgs.gawk pkgs.gnugrep pkgs.gnused ];

  vars = attrs: lib.concatStrings (lib.mapAttrsToList (k: v: "${k}=${lib.escapeShellArg v}\n") attrs);

  script = { name, file, prelude, inputs ? common, strict ? false }: pkgs.writeShellApplication {
    inherit name;
    runtimeInputs = inputs;
    bashOptions = [ "nounset" "pipefail" ] ++ lib.optional strict "errexit";
    text = prelude + builtins.readFile file;
  };

  disk = cfg.backup.disk;
  diskMount = "${utils.escapeSystemdPath disk.mount}.mount";

  obsHook = script {
    name = "pve-backup-obs-hook";
    file = ./backup/obs-hook;
    inputs = common ++ [ pkgs.jq ];
    prelude = vars { HA_MQTT = haMqtt; EXTERNAL_STORAGE = disk.storage; LOCAL_STORAGE = cfg.backup.localStorage; };
  };
  obsRegister = script {
    name = "pve-backup-obs-register";
    file = ./backup/obs-register;
    strict = true;
    prelude = vars {
      HA_MQTT = haMqtt;
      EXPIRE_AFTER = toString cfg.backup.observability.expireAfter;
      EXTERNAL_DUMP = "${disk.mount}/dump";
      AREA = cfg.area;
    };
  };
  offsiteHook = name: o: script {
    name = "vzdump-hook-${name}";
    file = ./backup/offsite;
    prelude = vars {
      NAME = name;
      VMID_EXPECTED = toString o.vmid;
      CRYPT_REMOTE = o.remote;
      OFFSITE_STOREID = o.storage;
      OFFSITE_WEEKDAY = toString o.weekday;
      RCLONE = lib.getExe pkgs.rclone;
      RCLONE_CONF = o.rcloneConfig;
    };
  };
  hooks = lib.optional cfg.backup.observability.enable obsHook
    ++ lib.mapAttrsToList offsiteHook cfg.backup.offsite
    ++ cfg.backup.hooks;
  dispatcher = script {
    name = "pve-vzdump-hook";
    file = ./backup/vzdump-hook;
    inputs = [ ];
    # vzdump clears the environment, so nix's bash falls back to PATH=/no-such-path
    # and the children lose hostname and lxc-attach: restore what `path = [ "/usr" ]`
    # gives the units. Children still prepend their own runtimeInputs.
    prelude = ''
      export PATH="/usr/bin:/usr/sbin:$PATH"
      CHILDREN=(${lib.concatMapStringsSep " " lib.getExe hooks})
    '';
  };

  healthReport = script {
    name = "pve-health-report";
    file = ./health/report;
    prelude = vars { HA_MQTT = haMqtt; NIC = cfg.health.nic; THIN_POOL = toString cfg.health.thinPool; };
  };
  healthRegister = script {
    name = "pve-health-register";
    file = ./health/register;
    strict = true;
    prelude = vars { HA_MQTT = haMqtt; EXPIRE_AFTER = toString cfg.health.expireAfter; AREA = cfg.area; THIN_POOL = toString cfg.health.thinPool; };
  };

  trimRun = script {
    name = "pve-trim";
    file = ./trim/run;
    prelude = "";
  };

  idleCheck = script {
    name = "pve-idle-check";
    file = ./idle/check;
    strict = true;
    prelude = vars {
      AFTER = toString (cfg.idle.minutes * 60);
      CONTAINERS = toString cfg.idle.containers;
      UNITS = toString cfg.idle.units;
      CGROUP = "/sys/fs/cgroup";
      RUN = "/run/pve-idle";
      UPTIME = "/proc/uptime";
    };
  };

  powerPin = script {
    name = "pve-power-pin";
    file = ./power/pin;
    prelude = vars { NIC = toString cfg.power.nic; BACKUP_UUID = toString cfg.power.diskUuid; };
  };

  gpuAllocate = import ./gpu/allocate.nix { inherit pkgs; inherit (cfg.gpu) vms hostpci; };
  # qm and update-initramfs run Debian's own scripts: keep nix's tools off their PATH.
  gpuReprime = script {
    name = "pve-gpu-reprime";
    file = ./gpu/reprime;
    inputs = [ ];
    prelude = "";
  };
  gpuAssign = script {
    name = "pve-gpu-hookscript";
    file = ./gpu/assign;
    inputs = [ ];
    prelude = ''
      HOOKSCRIPT=local:snippets/gpu-allocate.pl
      VMS=(${toString cfg.gpu.vms})
    '';
  };

  modprobeFiles = lib.mapAttrs (name: text: pkgs.writeText "${name}.conf" text) cfg.modprobe;
  modprobeRefresh = script {
    name = "pve-modprobe-refresh";
    file = ./modprobe/refresh;
    strict = true;
    inputs = [ ];
    prelude = "FILES=(${toString (lib.mapAttrsToList (name: f: lib.escapeShellArg "/etc/modprobe.d/${name}.conf=${f}") modprobeFiles)})\n";
  };

  activation = package: extra: lib.recursiveUpdate {
    wantedBy = [ "system-manager.target" ];
    path = [ "/usr" ];
    restartTriggers = [ package ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = lib.getExe package;
    };
  } extra;

  registrar = after: package: {
    wantedBy = [ "multi-user.target" ];
    wants = [ "network-online.target" ];
    after = [ "network-online.target" ] ++ after;
    path = [ "/usr" ];
    restartTriggers = [ package ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "-${lib.getExe package}";
    };
  };
in
{
  options.dnix.node = {
    area = mkOption {
      type = types.str;
      description = "Area suggested to Home Assistant for the node's devices.";
    };

    backup = {
      disk = mkOption {
        type = types.nullOr (types.submodule {
          options = {
            uuid = mkOption {
              type = types.str;
              description = "Filesystem UUID of the backup disk; its appearance starts the mount unit.";
            };
            mount = mkOption {
              type = types.str;
              description = "Where the disk is mounted; the consumer supplies the matching systemd mount unit.";
            };
            storage = mkOption {
              type = types.str;
              description = "Id of the Proxmox storage that points at the disk.";
            };
          };
        });
        default = null;
        description = "The external backup disk, or null when the node has none.";
      };
      localStorage = mkOption {
        type = types.str;
        default = "local";
        description = "Id of the Proxmox storage that holds the node's local backups.";
      };
      observability = {
        enable = mkEnableOption "the backup sensors in Home Assistant";
        expireAfter = mkOption {
          type = types.ints.positive;
          default = 108000;
          description = "Seconds without an update before the external backup's `last_run` sensor becomes unavailable.";
        };
      };
      hooks = mkOption {
        type = types.listOf types.package;
        default = [ ];
        description = "Extra vzdump hook programs, run by the dispatcher after the module's own.";
      };
      offsite = mkOption {
        type = types.attrsOf (types.submodule {
          options = {
            vmid = mkOption {
              type = types.ints.positive;
              description = "Id of the guest whose backup is copied.";
            };
            remote = mkOption {
              type = types.str;
              description = "Name of the rclone crypt remote the archive and log are copied to.";
            };
            rcloneConfig = mkOption {
              type = types.str;
              description = "Path of the rclone configuration file on the node, which the consumer provisions.";
            };
            storage = mkOption {
              type = types.str;
              default = disk.storage;
              defaultText = lib.literalExpression "config.dnix.node.backup.disk.storage";
              description = "Id of the Proxmox storage whose backup job ships offsite.";
            };
            weekday = mkOption {
              type = types.ints.between 1 7;
              description = "ISO weekday, 1 for Monday to 7 for Sunday, on which the copy ships.";
            };
          };
        });
        default = { };
        description = "Offsite copies of single guests' backups, by name.";
      };
    };

    health = {
      enable = mkEnableOption "the NIC hang and heartbeat sensors in Home Assistant";
      nic = mkOption {
        type = types.str;
        description = "Name of the network interface the health status is labelled with; it does not filter the hang count.";
      };
      expireAfter = mkOption {
        type = types.ints.positive;
        default = 1200;
        description = "Seconds after which the heartbeat and storage sensors with no update show as unavailable.";
      };
      thinPool = mkOption {
        type = types.nullOr types.str;
        default = null;
        example = "pve/data";
        description = "LVM thin pool whose data and metadata use is published in percent; none when null.";
      };
    };

    trim = {
      enable = mkEnableOption "a scheduled fstrim of every running container";
      calendar = mkOption {
        type = types.str;
        default = "Mon 02:00";
        description = "Systemd calendar expression of the trim run.";
      };
    };

    power = {
      enable = mkEnableOption "powertop autotune and the powersave governor once the guests are up";
      nic = mkOption {
        type = types.nullOr types.str;
        default = null;
        description = "Network interface whose runtime power management is pinned on after autotuning; none when null.";
      };
      diskUuid = mkOption {
        type = types.nullOr types.str;
        default = null;
        description = "Filesystem UUID of a USB backup disk whose runtime power management is pinned on and whose autosuspend is turned off; none when null.";
      };
    };

    idle = {
      enable = mkEnableOption "powering the node off once nothing has used it for a while";
      minutes = mkOption {
        type = types.ints.positive;
        default = 15;
        description = "Minutes with nothing in use before the node powers off.";
      };
      containers = mkOption {
        type = types.listOf types.ints.positive;
        default = [ ];
        description = "Ids of containers that do not keep the node awake while running, unless one has a login session, a nix-daemon client or a running unit of `units`.";
      };
      units = mkOption {
        type = types.listOf (types.strMatching "[A-Za-z0-9:_.@-]+");
        default = [ ];
        example = [ "ci-job.service" ];
        description = "Units, with their suffix, that keep the node awake while they run in one of `containers`. Each is directly in `system.slice` or `user.slice`.";
      };
    };

    gpu = {
      vms = mkOption {
        type = types.listOf types.ints.positive;
        default = [ ];
        description = "Ids of the VMs that take turns holding the GPU.";
      };
      hostpci = mkOption {
        type = types.str;
        description = "Value of the `hostpci0` entry that gives a VM the GPU.";
      };
    };

    modprobe = mkOption {
      type = types.attrsOf types.lines;
      default = { };
      description = "Contents of `/etc/modprobe.d/NAME.conf` files, by name.";
    };
  };

  config = lib.mkMerge [
    {
      nixpkgs.hostPlatform = "x86_64-linux";
      services.userborn.enable = false;
    }

    (mkIf (disk != null) {
      environment.etc."udev/rules.d/99-pve-backup-disk.rules" = {
        text = ''ACTION=="add", SUBSYSTEM=="block", ENV{ID_FS_UUID}=="${disk.uuid}", TAG+="systemd", ENV{SYSTEMD_WANTS}="${diskMount}"'' + "\n";
        mode = "0644";
        replaceExisting = true;
      };
    })

    (mkIf (hooks != [ ]) {
      environment.etc."vzdump-hook".source = lib.getExe dispatcher;
    })

    (mkIf cfg.backup.observability.enable {
      assertions = [{
        assertion = disk != null;
        message = "dnix.node.backup.observability needs dnix.node.backup.disk.";
      }];
      environment.systemPackages = [ obsRegister ];
      systemd.services.pve-backup-obs-register = registrar [ diskMount ] obsRegister;
    })

    (mkIf cfg.health.enable {
      environment.systemPackages = [ healthRegister healthReport ];
      systemd.services.pve-health-register = registrar [ ] healthRegister;
      systemd.services.pve-health-report = {
        wants = [ "network-online.target" ];
        after = [ "network-online.target" ];
        path = [ "/usr" ];
        serviceConfig = {
          Type = "oneshot";
          TimeoutStartSec = "4min";
          ExecStart = lib.getExe healthReport;
        };
      };
      systemd.timers.pve-health-report = {
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnBootSec = "2min";
          OnUnitActiveSec = "5min";
          AccuracySec = "30s";
          Persistent = false;
        };
      };
    })

    (mkIf cfg.trim.enable {
      systemd.services.pve-trim = {
        after = [ "pve-guests.service" ];
        path = [ "/usr" ];
        serviceConfig = {
          Type = "oneshot";
          TimeoutStartSec = "1h";
          ExecStart = lib.getExe trimRun;
        };
      };
      systemd.timers.pve-trim = {
        wantedBy = [ "timers.target" ];
        # No catch-up: after an outage it would land among the backup jobs' own catch-up runs.
        timerConfig.OnCalendar = cfg.trim.calendar;
      };
    })

    (mkIf cfg.power.enable {
      systemd.services.powertop-autotune = {
        wantedBy = [ "multi-user.target" ];
        after = [ "pve-guests.service" ];
        path = [ "/usr" ];
        restartTriggers = [ powerPin ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = "${pkgs.powertop}/bin/powertop --auto-tune";
          ExecStartPost = [
            "${pkgs.bash}/bin/sh -c 'for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo powersave > \"$g\"; done'"
            (lib.getExe powerPin)
          ];
        };
      };
    })

    (mkIf cfg.idle.enable {
      systemd.services.pve-idle = {
        path = [ "/usr" ];
        serviceConfig = {
          Type = "oneshot";
          TimeoutStartSec = 50;
          ExecStart = lib.getExe idleCheck;
        };
      };
      systemd.timers.pve-idle = {
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "minutely";
          AccuracySec = "5s";
        };
      };
    })

    (mkIf (cfg.gpu.vms != [ ]) {
      systemd.tmpfiles.settings."10-pve-gpu" = {
        "/var/lib/vz/snippets/gpu-allocate.pl"."L+".argument = "${gpuAllocate}";
        "/var/lib/vz/snippets/gpu-reprime.sh"."L+".argument = lib.getExe gpuReprime;
      };
      systemd.services.pve-gpu-hookscript = activation gpuAssign {
        requires = [ "pve-cluster.service" ];
        after = [ "pve-cluster.service" ];
      };
    })

    (mkIf (cfg.modprobe != { }) {
      environment.etc = lib.mapAttrs' (name: f: lib.nameValuePair "modprobe.d/${name}.conf" {
        source = f;
        mode = "0644";
        replaceExisting = true;
      }) modprobeFiles;
      systemd.services.pve-modprobe-refresh = activation modprobeRefresh {
        serviceConfig.StateDirectory = "pve-modprobe-refresh";
      };
    })
  ];
}
