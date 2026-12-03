{ config, lib, ... }:

let
  ai = config.home-manager.users.${config.dnix.ai.user}.dnix.ai;
in
{
  options.dnix.ai.user = lib.mkOption {
    type = lib.types.str;
    description = "The user whose home-manager configuration the machine's policy files come from.";
  };

  config.environment.etc = lib.mkIf ai.enable (lib.mkMerge [
    (lib.mkIf ai.claude.enable {
      "claude-code/managed-settings.json".source = "${ai.claude.managedSettings}/managed-settings.json";
    })
    (lib.mkIf ai.codex.enable {
      "codex/managed_config.toml".source = ai.codex.managedConfig;
    })
    (lib.mkIf (ai.codex.enable && ai.codex.requirements != { }) {
      "codex/requirements.toml".source = ai.codex.managedRequirements;
    })
  ]);
}
