{ lib, ... }:

{
  imports = [
    ./mac-apps.nix ./home-folders.nix ./chrome.nix ./karabiner.nix ./ghostty ./git.nix
    (lib.mkRenamedOptionModule [ "dnix" "macApps" "apps" ] [ "dnix" "desktop" "macApps" "apps" ])
    (lib.mkRenamedOptionModule [ "dnix" "homeFolders" "create" ] [ "dnix" "desktop" "homeFolders" "create" ])
    (lib.mkRenamedOptionModule [ "dnix" "homeFolders" "hidden" ] [ "dnix" "desktop" "homeFolders" "hidden" ])
    (lib.mkRenamedOptionModule [ "dnix" "homeFolders" "icloudLinks" ] [ "dnix" "desktop" "homeFolders" "icloudLinks" ])
  ];

  options.dnix.desktop.enable = lib.mkEnableOption "a machine with a screen";
}
