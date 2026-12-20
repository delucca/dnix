{ config, lib, pkgs, ... }:

let
  cfg = config.dnix.desktop;
  layer = cfg.capsLayer;

  hyper = [ "left_command" "left_control" "left_option" "left_shift" ];
  anyModifier = { optional = [ "any" ]; };
  inLayer = [ { type = "variable_if"; name = "caps_layer"; value = true; } ];

  keys = lib.stringToCharacters "abcdefghijklmnopqrstuvwxyz1234567890" ++ [
    "grave_accent_and_tilde" "hyphen" "equal_sign" "open_bracket" "close_bracket"
    "backslash" "non_us_pound" "semicolon" "quote" "comma" "period" "slash"
    "non_us_backslash" "spacebar" "return_or_enter" "tab" "delete_or_backspace"
    "delete_forward" "escape" "up_arrow" "down_arrow" "left_arrow" "right_arrow"
    "home" "end" "page_up" "page_down"
  ] ++ map (n: "f${toString n}") (lib.range 1 12);

  hyperKeys = lib.subtractLists (lib.attrNames layer.arrows ++ lib.attrNames layer.bindings) keys;

  inLayerKey = key: to: {
    type = "basic";
    conditions = inLayer;
    from = { key_code = key; modifiers = anyModifier; };
    inherit to;
  };

  rules = [
    {
      description = "Caps Lock: hold for the caps layer, tap for Caps Lock";
      manipulators = [ {
        type = "basic";
        from = { key_code = "caps_lock"; modifiers = anyModifier; };
        to = [ { set_variable = { name = "caps_layer"; value = true; key_up_value = false; }; } ];
        # macOS ignores a Caps Lock press shorter than its accidental-keystroke delay.
        to_if_alone = [ { key_code = "caps_lock"; hold_down_milliseconds = 200; } ];
      } ];
    }
    {
      description = "Caps layer: arrows, with no modifiers";
      manipulators = lib.mapAttrsToList (key: arrow: inLayerKey key [ { key_code = arrow; } ]) layer.arrows;
    }
  ] ++ lib.optional (layer.bindings != { }) {
    description = "Caps layer: bindings";
    manipulators = lib.mapAttrsToList inLayerKey layer.bindings;
  } ++ [
    {
      description = "Caps layer: every other key as hyper (shift, control, option, command)";
      manipulators = map (key: inLayerKey key [ { key_code = key; modifiers = hyper; } ]) hyperKeys;
    }
  ];

  karabinerJson = pkgs.writeText "karabiner.json" (builtins.toJSON {
    profiles = [ {
      name = "Default profile";
      selected = true;
      virtual_hid_keyboard.keyboard_type_v2 = layer.keyboardType;
      complex_modifications.rules = rules;
    } ];
  });
in
{
  options.dnix.desktop.capsLayer = {
    enable = lib.mkEnableOption "a Karabiner-Elements Caps Lock layer: hold for arrows and hyper keys, tap for Caps Lock";
    keyboardType = lib.mkOption {
      type = lib.types.enum [ "ansi" "iso" "jis" ];
      default = "ansi";
      description = "Physical keyboard layout Karabiner's virtual keyboard uses.";
    };
    arrows = lib.mkOption {
      type = lib.types.attrsOf (lib.types.enum [ "up_arrow" "down_arrow" "left_arrow" "right_arrow" ]);
      default = { w = "up_arrow"; a = "left_arrow"; s = "down_arrow"; d = "right_arrow"; };
      description = "Keys that send a plain arrow while the layer is held, by key code.";
    };
    bindings = lib.mkOption {
      type = lib.types.attrsOf (lib.types.listOf (lib.types.attrsOf lib.types.anything));
      default = { };
      description = "Keys that send these Karabiner `to` events while the layer is held, by key code.";
    };
  };

  config = lib.mkIf (cfg.enable && layer.enable && pkgs.stdenv.hostPlatform.isDarwin) {
    # Karabiner does not reload a symlinked karabiner.json, so this writes a regular file.
    home.activation.karabinerConfig = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
      target=${lib.escapeShellArg "${config.xdg.configHome}/karabiner/karabiner.json"}
      if ! cmp -s ${karabinerJson} "$target"; then
        run mkdir -p "$(dirname "$target")"
        run install -m 600 ${karabinerJson} "$target"
      fi
    '';
  };
}
