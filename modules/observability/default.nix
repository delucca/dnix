{ config, lib, pkgs, ... }:

let
  cfg = config.dnix.observability;
  env = lib.filterAttrs (_: v: v != null) {
    HA_MQTT_HOST = cfg.broker.host;
    HA_MQTT_PORT = toString cfg.broker.port;
    HA_MQTT_USER = cfg.broker.user;
    HA_MQTT_PASSWORD_FILE = cfg.broker.passwordFile;
    HA_MQTT_DISCOVERY_PREFIX = cfg.discoveryPrefix;
    HA_MQTT_DEVICE_MANUFACTURER = cfg.device.manufacturer;
    HA_MQTT_DEVICE_MODEL = cfg.device.model;
  };
  package = pkgs.writeShellApplication {
    name = "ha-mqtt";
    runtimeInputs = [ pkgs.mosquitto pkgs.jq ];
    text = lib.concatStrings (lib.mapAttrsToList (k: v: "export ${k}=\${${k}:-${lib.escapeShellArg v}}\n") env)
      + builtins.readFile ./ha-mqtt.sh;
  };
in
{
  options.dnix.observability = {
    enable = lib.mkEnableOption "the ha-mqtt publisher";
    broker = {
      host = lib.mkOption {
        type = lib.types.str;
        description = "Host name or address of the MQTT broker.";
      };
      port = lib.mkOption {
        type = lib.types.port;
        default = 1883;
        description = "TCP port the publisher connects to on the broker.";
      };
      user = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "Broker user name; when null the calling user's name is used.";
      };
      passwordFile = lib.mkOption {
        type = lib.types.str;
        description = "Runtime path of the file that holds the broker password, readable by the calling service.";
      };
    };
    discoveryPrefix = lib.mkOption {
      type = lib.types.str;
      default = "homeassistant";
      description = "MQTT topic prefix Home Assistant discovers entities under.";
    };
    device = {
      manufacturer = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "Manufacturer shown on the published device.";
      };
      model = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "Model shown on the published device.";
      };
    };
    package = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      default = package;
      description = "The `ha-mqtt` command, built with the broker settings above as its defaults.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];
  };
}
