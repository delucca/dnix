{ lib, ... }:

{
  imports = [
    ./mac-apps.nix ./home-folders.nix ./chrome.nix ./karabiner.nix ./ghostty ./git.nix
    (lib.mkRemovedOptionModule [ "dnix" "desktop" "disableSiriShortcut" ]
      "The Siri shortcut guard only served Superkey's Caps hyper key; use dnix.desktop.capsLayer instead.")
  ];

  options.dnix.desktop.enable = lib.mkEnableOption "a machine with a screen";
}
