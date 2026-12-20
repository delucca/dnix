# desktop

Configure a desktop with Ghostty and Git, plus macOS app copying, home folders and a Chrome debugging session.
The Home Manager module applies Git settings and Ghostty configuration on every platform; app copying, folder management, Chrome and the optional Caps Lock layer run only on Darwin.

## Use

On macOS, install Google Chrome at `/Applications/Google Chrome.app` and provide the `MonoLisaCode` font used by the Ghostty configuration.
With [the dnix input available](../../README.md#use-a-module), add:

```nix
{ inputs, ... }: {
  imports = [ inputs.dnix.homeManagerModules.desktop ];
  dnix.desktop.enable = true;
}
```

The module installs Ghostty's app bundle on Darwin. On other platforms it writes the configuration but does not install Ghostty.

## Desktop behavior

- [App copying](mac-apps.nix) installs `dnix.desktop.macApps.apps` bundles into `/Applications`. That directory must be writable by the user; otherwise activation warns and skips the bundle. Ghostty's self-updater is disabled, so update it through the consumer's flake lock.
- [Home folder settings](home-folders.nix) create directories (`dnix.desktop.homeFolders.create`), hide them in Finder (`dnix.desktop.homeFolders.hidden`) or link them into iCloud Drive (`dnix.desktop.homeFolders.icloudLinks`). Existing real directories are left in place with a warning.
- [Chrome](chrome.nix) uses a separate `~/.chrome-debug-profile` with DevTools on port 9222. `chrome_up [url]` starts it and waits for readiness; `chrome_down` stops that profile. Chrome itself is an external prerequisite.
- [The Caps Lock layer](karabiner.nix) is opt-in through `dnix.desktop.capsLayer.enable` and needs Karabiner-Elements installed by the consumer. Holding Caps Lock turns on a layer and tapping it toggles Caps Lock. In the layer, `arrows` keys send plain arrows with no modifiers, `bindings` maps a key to Karabiner `to` events, and every other key is sent with Shift, Control, Option and Command. The module writes `~/.config/karabiner/karabiner.json` as a regular file on each switch, because Karabiner does not reload a symlinked configuration, and sets the virtual keyboard type from `keyboardType`.

## Git and terminal settings

[Git settings](git.nix) enable Git LFS, aliases and difftastic as a diff tool. Identity, signing and merge-tool selection belong in your own `programs.git` configuration. Conflicting settings may need `lib.mkForce`.

The [Ghostty configuration](ghostty/config) contains the font, theme, keybindings and clipboard behavior. The [module entry point](default.nix) links the imported components and their options.
