{ pkgs, nixpkgs, home-manager }:

let
  shared = ../harnesses/shared;
  agentMd = import ../harnesses/antigravity/agent-md.nix { inherit pkgs; };
  agentToml = import ../harnesses/codex/agent-toml.nix { inherit pkgs; };
  yaml = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  craft = test: pkgs.runCommand "ai-${test}" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-${test}/tests/test_${test}.py ${shared} 2>&1 | tee $out
  '';
in
{
  ai-dsession = pkgs.runCommand "ai-dsession" { } ''
    ${pkgs.python3}/bin/python3 ${../dsession/tests/test_dsession.py} ${../dsession/dsession.py} 2>&1 | tee $out
  '';

  ai-dwork =
    let
      lib = pkgs.lib;
      evaluate = ai: (home-manager.lib.homeManagerConfiguration {
        inherit pkgs;
        modules = [
          ../default.nix
          {
            home = { username = "person"; homeDirectory = "/Users/person"; stateVersion = "26.05"; };
            dnix.ai = lib.recursiveUpdate { enable = true; secrets.readCommand = [ "reader" ]; } ai;
          }
        ];
      }).config;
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
          builtins.readFile on.home.file."Work/AGENTS.md".source == builtins.readFile ../dwork/AGENTS.md;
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
          builtins.readFile (evaluate { dwork = { enable = true; instructions = ../dwork/README.md; }; skills.use-linear = linear; }).home.file."Work/AGENTS.md".source == builtins.readFile ../dwork/README.md;
        "issuesUnder without instructions fails" = !(works { dwork = { enable = true; issuesUnder = "work"; }; });
        "cwd without instructions fails" = !(works { dwork = { enable = true; cwd = "~/Developer"; }; });
        "cwd with harness agy fails" = !(works { dwork = { enable = true; cwd = "~/Developer"; harness = "agy"; instructions = ../dwork/README.md; }; });
        "cwd and issuesUnder with instructions are in the settings" =
          let c = evaluate { dwork = { enable = true; cwd = "~/Developer"; issuesUnder = "work"; instructions = ../dwork/README.md; }; skills.use-linear = linear; };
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
        DWORK_AGENTS=${../dwork/AGENTS.md} ${pkgs.python3}/bin/python3 ${../dwork/tests/test_dwork.py} ${lib.head (dwork on)}/bin/dwork ${shared}/lib 2>&1 | tee -a $out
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

  ai-use-browser = pkgs.runCommand "ai-use-browser" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-browser/tests/test_use_browser.py ${shared} 2>&1 | tee $out
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-browser/tests/test_safari.py ${shared} 2>&1 | tee -a $out
  '';

  ai-use-linear = pkgs.runCommand "ai-use-linear" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-linear/tests/test_client.py ${shared} 2>&1 | tee $out
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-linear/tests/test_linear.py ${shared} 2>&1 | tee -a $out
  '';

  ai-use-email = pkgs.runCommand "ai-use-email" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-email/tests/test_mail.py ${shared} 2>&1 | tee $out
  '';

  ai-use-whatsapp = pkgs.runCommand "ai-use-whatsapp" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/use-whatsapp/tests/test_whatsapp.py ${shared} 2>&1 | tee $out
  '';

  ai-read-slack = pkgs.runCommand "ai-read-slack" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/read-slack/tests/test_read_slack.py ${shared} 2>&1 | tee $out
  '';

  ai-organize-work = pkgs.runCommand "ai-organize-work" { } ''
    ${pkgs.python3}/bin/python3 ${shared}/skills/organize-work/tests/test_stub_tracker.py ${shared} 2>&1 | tee $out
    ${pkgs.python3}/bin/python3 ${shared}/skills/organize-work/tests/test_contract.py ${shared} 2>&1 | tee -a $out
  '';
}
