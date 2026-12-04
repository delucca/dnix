{ pkgs }:

[
  (pkgs.callPackage ./agent-browser.nix { })
  (pkgs.callPackage ./lightpanda.nix { })
]
