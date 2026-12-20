{ lib, ... }:

{
  imports = [
    ./mac-apps.nix ./home-folders.nix ./chrome.nix ./karabiner.nix ./ghostty ./git.nix
  ];

  options.dnix.desktop.enable = lib.mkEnableOption "a machine with a screen";
}
