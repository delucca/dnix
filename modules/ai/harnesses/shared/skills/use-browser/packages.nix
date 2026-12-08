{ pkgs }:

[
  (pkgs.callPackage ./agent-browser.nix { })
  (pkgs.callPackage ./lightpanda.nix { })
] ++ pkgs.lib.optional pkgs.stdenv.hostPlatform.isLinux pkgs.socat
