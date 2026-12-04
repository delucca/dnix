# ~/.claude/settings.json belongs to the CLI: it writes runtime state there and
# deletes the file when a write fails, which a read-only store link provokes
# (home-manager issue 9831). So policy goes to the managed file, which
# darwinModules.ai or nixosModules.ai installs from dnix.ai.claude.settings.
{ config, lib, pkgs, ... }:

let
  ai = config.dnix.ai;
  cfg = ai.claude;
  jsonFormat = pkgs.formats.json { };
  hook = command: { hooks = [{ type = "command"; inherit command; }]; };
  rulePath = p: if lib.hasPrefix "/" p then "/${p}" else p;
  # The shipped skills leave files in /tmp for the next command, and Codex's profile allows it.
  writable = ai.protectLogin.writable ++ [ "/tmp" ];

  sandboxPlaceholders = map (f: "/${f}") [
    ".bash_profile" ".bashrc" ".gitconfig" ".gitmodules" ".mcp.json" ".profile" ".ripgreprc" ".zprofile" ".zshrc"
    ".claude/.cc-writes" ".claude/launch.json" ".claude/loop.md" ".claude/scheduled_tasks.json" ".claude/settings.json" ".claude/settings.local.json"
  ]
  ++ lib.concatMap (d: [ "/${d}" "!/${d}/" ]) [
    ".idea" ".vscode"
    ".claude/agents" ".claude/commands" ".claude/hooks" ".claude/output-styles" ".claude/routines" ".claude/skills" ".claude/workflows"
  ];
  vendorPath = "$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin";
in
{
  options.dnix.ai.claude = {
    enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Install the skills, agents and instructions for Claude Code.";
    };

    settings = lib.mkOption {
      inherit (jsonFormat) type;
      default = { };
      description = "managed-settings.json; lists from several definitions are concatenated.";
    };

    managedSettings = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      description = "A directory holding the rendered managed-settings.json.";
    };

    install.enable = lib.mkEnableOption "installing the Claude Code CLI with claude.ai/install.sh when no claude is on PATH";

    patchModeBadge.enable = lib.mkEnableOption "patching the Claude Code binary to drop the permission-mode badge and the idle \"for agents\" footer";
  };

  config = lib.mkIf (ai.enable && cfg.enable) (lib.mkMerge [{
    dnix.ai.claude.settings = lib.mkMerge [
      {
        managedSourcesBehavior = "merge";
        preferredNotifChannel = "notifications_disabled";
        env.CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS = "1";
        hooks.PreToolUse = [
          ((hook "~/.config/ai/common/hooks/check-pinned-versions.sh") // { matcher = "Edit|Write"; })
        ];
      }
      (lib.mkIf ai.skipPermissions.enable {
        permissions.defaultMode = "bypassPermissions";
        skipDangerousModePermissionPrompt = true;
      })
      (lib.mkIf ai.protectLogin.enable {
        allowManagedHooksOnly = true;
        allowManagedMcpServersOnly = true;
        allowedMcpServers = [ ];
        allowManagedPermissionRulesOnly = true;
        permissions = {
          deny = lib.concatMap (p: [ "Read(${rulePath p})" "Edit(${rulePath p})" ]) ([ "/proc" ] ++ ai.protectLogin.credentials);
          blockWritesOutsideWorkingDirectories = true;
          additionalDirectories = writable;
        };
        sandbox = {
          enabled = true;
          failIfUnavailable = true;
          allowUnsandboxedCommands = false;
          autoAllowBashIfSandboxed = true;
          filesystem.allowWrite = writable;
          credentials = {
            envVars = [{ name = "CLAUDE_CODE_OAUTH_TOKEN"; mode = "deny"; }];
            files = map (path: { inherit path; mode = "deny"; }) ai.protectLogin.credentials;
          };
          network = {
            allowedDomains = [ "*" ];
            allowAllUnixSockets = true;
          };
        };
      })
    ];

    # Its own directory: Claude Code watches the settings file's parent, and a
    # bare store file would have it watch /nix/store.
    dnix.ai.claude.managedSettings = pkgs.runCommand "claude-managed-settings" { } ''
      install -Dm444 ${jsonFormat.generate "managed-settings.json" cfg.settings} $out/managed-settings.json
    '';

    programs.git.ignores = lib.mkIf (ai.protectLogin.enable && pkgs.stdenv.hostPlatform.isLinux) sandboxPlaceholders;

    home.file = {
      ".claude/CLAUDE.md".text = ai.instructionsText;
    }
    // lib.mapAttrs' (name: src: lib.nameValuePair ".claude/skills/${name}" { source = src; }) ai.resolved.skills
    // lib.mapAttrs' (name: src: lib.nameValuePair ".claude/agents/${name}.md" { source = src; }) ai.resolved.agents;

    # ~/.claude.json has no declarative layer; this keeps its mcpServers empty.
    home.activation.claudeJsonNoMcp = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
      if [ -f "$HOME/.claude.json" ] && [ "$(${pkgs.jq}/bin/jq -r '.mcpServers // {} | length' "$HOME/.claude.json" 2>/dev/null)" != "0" ]; then
        if ${pkgs.jq}/bin/jq '.mcpServers = {}' "$HOME/.claude.json" > "$HOME/.claude.json.tmp"; then
          run mv "$HOME/.claude.json.tmp" "$HOME/.claude.json"
        else
          rm -f "$HOME/.claude.json.tmp"
          warnEcho "claude: could not strip mcpServers from ~/.claude.json"
        fi
      fi
    '';
  }

  (lib.mkIf cfg.install.enable {
    home.activation.claudeCode = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
      if ! PATH="${vendorPath}:$PATH" command -v claude >/dev/null 2>&1; then
        run env PATH="${vendorPath}:$PATH" bash -c 'curl -fsSL https://claude.ai/install.sh | bash' \
          || warnEcho "claude-code: install failed -- re-run the switch, or run 'curl -fsSL https://claude.ai/install.sh | bash' by hand for the error."
      fi
    '';
  })

  (lib.mkIf cfg.patchModeBadge.enable {
    home.file.".local/bin/claude-patch-mode-badge" = {
      source = ./patch-mode-badge;
      executable = true;
    };

    home.activation.claudeModeBadge = lib.hm.dag.entryAfter ([ "writeBoundary" "linkGeneration" ] ++ lib.optional cfg.install.enable "claudeCode") ''
      run env PATH="/usr/bin:/bin:$PATH" "$HOME/.local/bin/claude-patch-mode-badge" \
        || warnEcho "claude-patch-mode-badge: patch failed -- re-run the switch, or run it by hand for the error."
    '';
  })
  ]);
}
