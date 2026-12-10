{
  description = "Daniel's shared nix modules";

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
      developer = ./modules/developer;
      notebooks = ./modules/notebooks;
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
    };
    packages.aarch64-darwin.setup-s3 = let pkgs = nixpkgs.legacyPackages.aarch64-darwin; in pkgs.writeShellApplication {
      name = "setup-s3";
      runtimeInputs = [ pkgs.awscli2 pkgs.rclone pkgs.jq ];
      text = builtins.readFile ./modules/node/backup/setup-s3;
    };
    checks.aarch64-darwin = let pkgs = nixpkgs.legacyPackages.aarch64-darwin; in
      import ./modules/ai/tests { inherit pkgs nixpkgs home-manager; } // {
        aws = import ./modules/aws/test.nix { inherit pkgs; };
        node = import ./modules/node/test.nix { inherit pkgs; };
        notebooks = import ./modules/notebooks/test.nix { inherit pkgs home-manager; };
        observability = import ./modules/observability/test.nix { inherit pkgs; };
      };
  };
}
