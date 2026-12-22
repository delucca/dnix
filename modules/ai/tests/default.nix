{ pkgs, nixpkgs, home-manager }:

let
  shared = ../shared;
  agentMd = import ../harnesses/antigravity/agent-md.nix { inherit pkgs; };
  agentToml = import ../harnesses/codex/agent-toml.nix { inherit pkgs; };
  yaml = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  craft = test: pkgs.runCommand "ai-${test}" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-${test}/tests/test_${test}.py ${shared} 2>&1 | tee $out
  '';
  evaluateIn = homeDirectory: ai: (home-manager.lib.homeManagerConfiguration {
    inherit pkgs;
    modules = [
      ../default.nix
      {
        home = { username = "person"; inherit homeDirectory; stateVersion = "26.05"; };
        dnix.ai = pkgs.lib.recursiveUpdate { enable = true; secrets.readCommand = [ "reader" ]; } ai;
      }
    ];
  }).config;
  evaluate = evaluateIn "/Users/person";
in
{
  ai-dsession = pkgs.runCommand "ai-dsession" { } ''
    ${pkgs.python3}/bin/python3 ${../launchers/dsession/tests/test_dsession.py} ${../launchers/dsession/dsession.py} 2>&1 | tee $out
  '';

  ai-dwork =
    let
      lib = pkgs.lib;
      linear = { enable = true; settings.scopes = [ "read" "write" ]; };
      off = evaluate { skills.use-linear = linear; };
      on = evaluate { dwork.enable = true; skills.use-linear = linear; };
      unlinked = evaluate { dwork.enable = true; };
      dwork = c: lib.filter (p: (p.name or "") == "dwork") c.home.packages;
      settings = builtins.fromJSON (builtins.unsafeDiscardStringContext on.xdg.configFile."dwork/config.json".text);
      wrapper = [ "wrap" "agent" "run" "claude" ];
      works = ai: (builtins.tryEval (evaluate ({ skills.use-linear = linear; } // ai)).home.packages).success;
      jsonOf = c: builtins.fromJSON (builtins.unsafeDiscardStringContext c.xdg.configFile."dwork/config.json".text);
      read = evaluate { dwork = { enable = true; reader = [ "my-linear" ]; }; };
      script = "${on.dnix.ai.resolved.skills.use-linear}/scripts/linear.py";
      cases = {
        "with dwork off nothing of it is installed" =
          !(off.home.file ? "Work/AGENTS.md") && !(off.xdg.configFile ? "dwork/config.json") && dwork off == [ ];
        "with dwork on the root's AGENTS.md is installed" =
          builtins.readFile on.home.file."Work/AGENTS.md".source == builtins.readFile ../launchers/dwork/AGENTS.md;
        "dwork runs the use-linear script the module installs" = lib.last settings.linear == builtins.unsafeDiscardStringContext script && builtins.pathExists script;
        "the root and the harness have their defaults" = settings.root == "~/Work" && settings.harness == "claude";
        "without use-linear evaluation fails" = !(builtins.tryEval unlinked.home.packages).success;
        "a reader replaces the use-linear script" = (jsonOf read).linear == [ "my-linear" ];
        "a reader needs dnix.ai" = !(builtins.tryEval (evaluate { enable = false; dsession.enable = true; dwork = { enable = true; reader = [ "my-linear" ]; }; }).home.packages).success;
        "a reader needs dsession" = !(builtins.tryEval (evaluate { dsession.enable = false; dwork = { enable = true; reader = [ "my-linear" ]; }; }).home.packages).success;
        "the clients start by their own names" = settings.launch.claude == [ "claude" ] && settings.launch.codex == [ "codex" ] && settings.launch.agy == [ "agy" ];
        "the start comment is on" = settings.startComment;
        "cwd and issuesUnder default to nothing" = settings.cwd == null && settings.issuesUnder == "";
        "instructions installs the file given" =
          builtins.readFile (evaluate { dwork = { enable = true; instructions = ../launchers/dwork/README.md; }; skills.use-linear = linear; }).home.file."Work/AGENTS.md".source == builtins.readFile ../launchers/dwork/README.md;
        "issuesUnder without instructions fails" = !(works { dwork = { enable = true; issuesUnder = "work"; }; });
        "cwd without instructions fails" = !(works { dwork = { enable = true; cwd = "~/Developer"; }; });
        "cwd with harness agy fails" = !(works { dwork = { enable = true; cwd = "~/Developer"; harness = "agy"; instructions = ../launchers/dwork/README.md; }; });
        "cwd and issuesUnder with instructions are in the settings" =
          let c = evaluate { dwork = { enable = true; cwd = "~/Developer"; issuesUnder = "work"; instructions = ../launchers/dwork/README.md; }; skills.use-linear = linear; };
          in (jsonOf c).cwd == "~/Developer" && (jsonOf c).issuesUnder == "work";
        "a launch command among the wrappers evaluates" =
          works { dsession.wrappers = [ wrapper ]; dwork = { enable = true; launch.claude = wrapper; }; };
        "a launch command outside the wrappers fails" = !(works { dwork = { enable = true; launch.claude = wrapper; }; });
        "a launch command ending in another client fails" =
          !(works { dsession.wrappers = [ [ "wrap" "codex" ] ]; dwork = { enable = true; launch.claude = [ "wrap" "codex" ]; }; });
        "a wrapper of one word fails" = !(works { dsession.wrappers = [ [ "claude" ] ]; dwork.enable = true; });
        "a wrapper ending in another word fails" = !(works { dsession.wrappers = [ [ "wrap" "run" ] ]; dwork.enable = true; });
      };
      failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
    in
    pkgs.runCommand "ai-dwork" { } (
      if failed != [ ] then "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
      else ''
        echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} module cases"} | tee $out
        DWORK_AGENTS=${../launchers/dwork/AGENTS.md} ${pkgs.python3}/bin/python3 ${../launchers/dwork/tests/test_dwork.py} ${lib.head (dwork on)}/bin/dwork ${shared}/lib 2>&1 | tee -a $out
      ''
    );

  ai-linear-worker =
    let
      lib = pkgs.lib;
      declared = settings: builtins.unsafeDiscardStringContext (toString ((pkgs.formats.json { }).generate "linear-worker-settings.json" settings));
      merge = c: builtins.unsafeDiscardStringContext c.home.activation.linearWorkerSettings.data;
      spaced = evaluateIn "/Users/person dir" { linearWorker = { enable = true; settings = keys; }; };
      activation = pkgs.writeText "linear-worker-activation.sh" spaced.home.activation.linearWorkerSettings.data;
      onLinux = (home-manager.lib.homeManagerConfiguration {
        pkgs = nixpkgs.legacyPackages.x86_64-linux;
        modules = [
          ../default.nix
          {
            home = { username = "worker"; homeDirectory = "/home/worker"; stateVersion = "26.05"; };
            dnix.ai = { enable = true; linearWorker = { enable = true; settings = keys; }; };
          }
        ];
      }).config;
      linuxPython = builtins.unsafeDiscardStringContext "${nixpkgs.legacyPackages.x86_64-linux.python3}/bin/python3";
      linuxPrelude = pkgs.writeText "linear-worker-linux-prelude.sh"
        (builtins.head (lib.splitString "run env" (builtins.unsafeDiscardStringContext onLinux.home.activation.linearWorkerSettings.data)));
      names = c: lib.filter (n: lib.hasPrefix ".linear/" n || lib.hasPrefix ".agents/" n) (lib.attrNames c.home.file);
      keys = { permissionMode = "auto"; locations.folders = [ "/Users/person/Work" ]; };
      off = evaluate { };
      bare = evaluate { linearWorker.enable = true; };
      on = evaluate { linearWorker = { enable = true; settings = keys; }; };
      text = evaluate { linearWorker = { enable = true; instructions = ../README.md; }; };
      both = evaluate { linearWorker = { enable = true; settings = keys; instructions = ../README.md; }; };
      guarded = evaluate { protectLogin.enable = true; linearWorker.enable = true; };
      forced = c: (builtins.tryEval (builtins.deepSeq [ (merge c) (toString c.home.file.".linear/AGENTS.md".source) (builtins.length c.home.packages) ] true)).success;
      cases = {
        "with the worker off nothing of it is installed" =
          names off == [ ] && !(off.home.activation ? linearWorkerSettings);
        "with the worker on and nothing declared, no file is written and no merge runs" =
          names bare == [ ] && !(bare.home.activation ? linearWorkerSettings);
        "the declared settings are the ones the merge is given" =
          lib.hasInfix (declared keys) (merge on) && !(lib.hasInfix (declared { }) (merge on));
        "the module declares no folder, mode or tunnel of its own" =
          bare.dnix.ai.linearWorker.settings == { }
          && lib.hasInfix (declared { a = 1; }) (merge (evaluate { linearWorker = { enable = true; settings.a = 1; }; }));
        "instructions installs the file given" =
          builtins.readFile text.home.file.".linear/AGENTS.md".source == builtins.readFile ../README.md;
        "with instructions and no settings only the file is installed" =
          names text == [ ".linear/AGENTS.md" ] && !(text.home.activation ? linearWorkerSettings);
        "no skill is linked under ~/.linear or ~/.agents" =
          names both == [ ".linear/AGENTS.md" ];
        "the merge and its file render with dwork off, and dwork's options stay at their defaults" =
          !both.dnix.ai.dwork.enable && forced both;
        "the merge finds the worker under Applications, merges into ~/.linear and uses the packaged flock" =
          lib.hasInfix "/Users/person/Applications/Linear Coding Worker.app/Contents/MacOS/linear-local-coding-worker" (merge on)
          && lib.hasInfix "/Users/person/.linear/local-coding-worker/config.json" (merge on)
          && lib.hasInfix (builtins.unsafeDiscardStringContext "${pkgs.flock}/bin/flock") (merge on)
          && lib.hasInfix (builtins.unsafeDiscardStringContext "${pkgs.coreutils}/bin/timeout 20 ${pkgs.python3}/bin/python3") (merge on);
        "the merge runs after the files are linked" =
          lib.all (d: lib.elem d on.home.activation.linearWorkerSettings.after) [ "writeBoundary" "linkGeneration" ];
        "protectLogin with the worker warns" =
          lib.any (lib.hasInfix "protectLogin") guarded.warnings && !(lib.any (lib.hasInfix "linearWorker") bare.warnings);
      };
      failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) cases);
    in
    pkgs.runCommand "ai-linear-worker" { nativeBuildInputs = [ pkgs.jq ]; } (
      if failed != [ ] then "echo ${lib.escapeShellArg "failed: ${lib.concatStringsSep "; " failed}"} >&2; exit 1"
      else ''
        echo ${lib.escapeShellArg "${toString (lib.length (lib.attrNames cases))} module cases"} | tee $out
        sh ${../launchers/linear-worker/tests/merge-settings-test.sh} ${../launchers/linear-worker/merge-settings.sh} ${pkgs.coreutils}/bin/timeout ${pkgs.python3}/bin/python3 ${pkgs.flock}/bin/flock ${activation} ${linuxPrelude} ${linuxPython} 2>&1 | tee -a $out
      ''
    );

  ai-codex-skill-budget = pkgs.runCommand "ai-codex-skill-budget" { } ''
    ${pkgs.python3}/bin/python3 ${../harnesses/codex/tests/codex-skill-budget.py} shared ${shared}/skills/* | tee $out
  '';

  ai-pinned-versions = pkgs.runCommand "ai-pinned-versions" { nativeBuildInputs = [ pkgs.jq ]; } ''
    sh ${shared}/hooks/tests/pinned-versions-test.sh ${shared}/hooks/check-pinned-versions.sh 2>&1 | tee $out
  '';

  ai-antigravity-agents = pkgs.runCommand "ai-antigravity-agents" { nativeBuildInputs = [ yaml ]; } ''
    mkdir rendered
    ${agentMd}/bin/agy-agent-md rendered ${shared}/agents/*.md
    python ${../harnesses/antigravity/tests/antigravity-agents.py} rendered 2>&1 | tee $out
  '';

  ai-antigravity-agent-md = pkgs.runCommand "ai-antigravity-agent-md" { } ''
    ${yaml}/bin/python3 ${../harnesses/antigravity/tests/test_agent_md.py} ${agentMd}/bin/agy-agent-md 2>&1 | tee $out
  '';

  ai-codex-agent-toml = pkgs.runCommand "ai-codex-agent-toml" { } ''
    ${pkgs.python3}/bin/python3 ${../harnesses/codex/tests/test_agent_toml.py} ${agentToml}/bin/codex-agent-toml 2>&1 | tee $out
  '';

  ai-review-diff-metrics =
    let diffMetrics = pkgs.callPackage "${shared}/skills/review/diff-metrics.nix" { };
    in pkgs.runCommand "ai-review-diff-metrics" { nativeBuildInputs = [ pkgs.git ]; } ''
      ${pkgs.python3}/bin/python3 ${shared}/skills/review/tests/test_diff_metrics.py ${diffMetrics}/bin/diff-metrics ${shared}/skills/review/scripts/diff_metrics.py ${pkgs.python3}/bin/python3 2>&1 | tee $out
    '';

  ai-review-cross-audit = pkgs.runCommand "ai-review-cross-audit" { nativeBuildInputs = [ pkgs.git ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/review/tests/test_cross_audit.py ${shared}/skills/review/scripts 2>&1 | tee $out
  '';

  ai-nixos = import ./nixos.nix { inherit pkgs nixpkgs home-manager; };

  ai-credential = pkgs.runCommand "ai-credential" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/lib/tests/test_credential.py ${shared}/lib 2>&1 | tee $out
  '';

  ai-emit = pkgs.runCommand "ai-emit" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/lib/tests/test_emit.py ${shared}/lib 2>&1 | tee $out
  '';

  ai-mcp-stdio = pkgs.runCommand "ai-mcp-stdio" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/lib/tests/test_mcp_stdio.py ${shared}/lib 2>&1 | tee $out
  '';

  ai-use-sketchup = pkgs.runCommand "ai-use-sketchup" { nativeBuildInputs = [ pkgs.ruby ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-sketchup/tests/test_sketchup.py ${shared} 2>&1 | tee $out
  '';

  ai-use-layout = pkgs.runCommand "ai-use-layout" { nativeBuildInputs = [ pkgs.ruby ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-layout/tests/test_sheets.py ${shared} 2>&1 | tee $out
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-layout/tests/test_layout_file.py ${shared} 2>&1 | tee -a $out
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-layout/tests/test_routines.py ${shared} 2>&1 | tee -a $out
    ${pkgs.python3.withPackages (ps: [ ps.pillow ])}/bin/python3 ${shared}/skills/use-layout/tests/test_page_images.py ${shared} 2>&1 | tee -a $out
  '';

  ai-use-enscape = pkgs.runCommand "ai-use-enscape" { nativeBuildInputs = [ pkgs.ruby ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-enscape/tests/test_enscape.py ${shared} 2>&1 | tee $out
  '';

  ai-vectorcraft = craft "vectorcraft";
  ai-figcraft = craft "figcraft";
  ai-glyphs = craft "glyphs";

  ai-use-browser = pkgs.runCommand "ai-use-browser" { nativeBuildInputs = [ pkgs.nodejs ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-browser/tests/test_use_browser.py ${shared} 2>&1 | tee $out
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-browser/tests/test_safari.py ${shared} 2>&1 | tee -a $out
  '';

  ai-use-linear = pkgs.runCommand "ai-use-linear" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-linear/tests/test_client.py ${shared} 2>&1 | tee $out
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-linear/tests/test_linear.py ${shared} 2>&1 | tee -a $out
  '';

  ai-use-email = pkgs.runCommand "ai-use-email" { nativeBuildInputs = [ pkgs.openssl ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-email/tests/test_mail.py ${shared} 2>&1 | tee $out
  '';

  ai-fetch-youtube-transcript = pkgs.runCommand "ai-fetch-youtube-transcript" { nativeBuildInputs = [ pkgs.bash pkgs.jq ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/fetch-youtube-transcript/tests/test_fetch.py ${shared} 2>&1 | tee $out
  '';

  ai-use-home-assistant = pkgs.runCommand "ai-use-home-assistant" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-home-assistant/tests/test_home_assistant.py ${shared} 2>&1 | tee $out
  '';

  ai-claude-patch-mode-badge = pkgs.runCommand "ai-claude-patch-mode-badge" { nativeBuildInputs = [ pkgs.perl pkgs.bash ]; } ''
    ${pkgs.python3}/bin/python3 ${../harnesses/claude/tests/test_patch_mode_badge.py} ${../harnesses/claude/patch-mode-badge} 2>&1 | tee $out
  '';

  ai-use-slack = pkgs.runCommand "ai-use-slack" { nativeBuildInputs = [ pkgs.nodejs ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-slack/tests/test_slack.py ${shared} 2>&1 | tee $out
    ${pkgs.python3.withPackages (ps: [ ps.requests ps.websocket-client ])}/bin/python3 ${shared}/skills/use-slack/tests/test_slack_real.py ${shared} 2>&1 | tee -a $out
  '';

  ai-use-context7 = pkgs.runCommand "ai-use-context7" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-context7/tests/test_context7.py ${shared} 2>&1 | tee $out
  '';

  ai-use-nia = pkgs.runCommand "ai-use-nia" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-nia/tests/test_nia.py ${shared} 2>&1 | tee $out
  '';

  ai-draw-diagram = pkgs.runCommand "ai-draw-diagram" { nativeBuildInputs = [ pkgs.bash ]; } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/draw-diagram/tests/test_validate.py ${shared} 2>&1 | tee $out
  '';

  ai-script-pins = pkgs.runCommand "ai-script-pins" { } ''
    ${pkgs.python3}/bin/python3 ${./test_script_pins.py} ${shared} 2>&1 | tee $out
  '';

  ai-common-paths = pkgs.runCommand "ai-common-paths" { } ''
    ${pkgs.python3}/bin/python3 ${./test_common_paths.py} ${shared} 2>&1 | tee $out
  '';

  ai-use-google-workspace = pkgs.runCommand "ai-use-google-workspace" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-google-workspace/tests/test_google_workspace.py ${shared} 2>&1 | tee $out
  '';

  ai-use-proxmox = pkgs.runCommand "ai-use-proxmox" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-proxmox/tests/test_proxmox.py ${shared} 2>&1 | tee $out
  '';

  ai-use-notion = pkgs.runCommand "ai-use-notion" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-notion/tests/test_notion.py ${shared} 2>&1 | tee $out
  '';

  ai-read-slack = pkgs.runCommand "ai-read-slack" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/read-slack/tests/test_read_slack.py ${shared} 2>&1 | tee $out
  '';

  ai-organize-work = pkgs.runCommand "ai-organize-work" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/organize-work/tests/test_stub_tracker.py ${shared} 2>&1 | tee $out
    ${pkgs.python3}/bin/python3 ${shared}/skills/organize-work/tests/test_contract.py ${shared} 2>&1 | tee -a $out
  '';
}
