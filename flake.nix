{
  description = "Shared Nix modules for developer environments, agent tools and Proxmox services";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-26.05-darwin";
    home-manager = {
      url = "github:nix-community/home-manager/release-26.05";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { self, nixpkgs, home-manager }: {
    homeManagerModules = {
      ai = ./modules/ai;
      aws = ./modules/aws;
      desktop = ./modules/desktop;
      shell = ./modules/shell;
      ssh = ./modules/ssh;
    };
    darwinModules = {
      ai = ./modules/ai/darwin.nix;
      nix = ./modules/nix;
      remoteLogin = ./modules/remote-login;
    };
    nixosModules = {
      ai = ./modules/ai/nixos.nix;
      guest = ./modules/guest;
      node = ./modules/node;
      observability = ./modules/observability;
      whatsappExport = ./modules/whatsapp-export;
      slackExport = ./modules/slack-export;
      emailExport = ./modules/email-export;
    };
    lib.ai = {
      shared = ./modules/ai/shared;
      codexSkillBudget = ./modules/ai/harnesses/codex/tests/codex-skill-budget.py;
    };
    packages.aarch64-darwin.setup-s3 = let pkgs = nixpkgs.legacyPackages.aarch64-darwin; in pkgs.writeShellApplication {
      name = "setup-s3";
      runtimeInputs = [ pkgs.awscli2 pkgs.rclone pkgs.jq ];
      text = builtins.readFile ./modules/node/backup/setup-s3;
    };
    checks.aarch64-darwin = let pkgs = nixpkgs.legacyPackages.aarch64-darwin; in
      import ./modules/ai/tests { inherit pkgs nixpkgs home-manager; } // {
        aws = import ./modules/aws/test.nix { inherit pkgs; };
        ai-exports = pkgs.runCommand "ai-exports" { } ''
          test -d ${self.lib.ai.shared}/skills
          test -d ${self.lib.ai.shared}/lib
          test -f ${self.lib.ai.codexSkillBudget}
          touch $out
        '';
        node = import ./modules/node/test.nix { inherit pkgs; };
        shell = import ./modules/shell/test.nix { inherit pkgs nixpkgs home-manager; };
        ssh = import ./modules/ssh/test.nix { inherit pkgs nixpkgs home-manager; };
        desktop = import ./modules/desktop/test.nix { inherit pkgs nixpkgs home-manager; };
        nix = import ./modules/nix/test.nix { inherit pkgs; };
        remote-login = import ./modules/remote-login/test.nix { inherit pkgs; };
        observability = import ./modules/observability/test.nix { inherit pkgs; };
        whatsapp-export = import ./modules/whatsapp-export/test.nix { inherit pkgs; };
        conversation-export = import ./modules/conversation-export/test.nix { inherit pkgs; };
        slack-export = import ./modules/slack-export/test.nix { inherit pkgs; };
      } // import ./modules/email-export/test.nix { inherit pkgs; };
  };
}
