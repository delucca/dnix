# remote-login

Turn on a Mac's Remote Login for listed accounts and keys only. The nix-darwin module starts macOS's own sshd, writes each account's authorized keys and refuses passwords, root and every account not listed.

## Use

With [the dnix input available](../../README.md#use-a-module), list each account and the keys it accepts:

```nix
{ inputs, ... }: {
  imports = [ inputs.dnix.darwinModules.remoteLogin ];
  dnix.remoteLogin = {
    enable = true;
    users.operator = [
      { key = "ssh-ed25519 AAAA... agent"; from = "100.64.0.10"; }
    ];
  };
}
```

`from` limits a key to the addresses it may log in from, as `authorized_keys` reads `from=`. Leave it out to accept the key from anywhere.

The keys nix-darwin writes come in addition to an account's own `~/.ssh/authorized_keys`. Removing a key from the list removes it from the Mac at the next switch.

## By hand on the Mac

- **Full Disk Access.** macOS keeps a remote session out of protected folders, such as Desktop, Documents, Mail and Messages, unless System Settings, General, Sharing, Remote Login, "Allow full disk access for remote users" is on. Privacy permissions are not settable from Nix.
- **Who may log in.** A list of users set under that same Remote Login panel is the `com.apple.access_ssh` group, which sshd checks as well. Set it to "All users" or add the listed accounts.
- **Reachability.** While the Mac sleeps or is off the network, a connection fails; nothing waits for it.
