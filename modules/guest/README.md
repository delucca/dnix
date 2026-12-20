# guest

Provide a NixOS base for an x86_64 Proxmox LXC container, with SSH, DHCP and optional administrator access.
Importing the module activates it; there is no `dnix.guest.enable` switch, and it does not configure a QEMU VM.

## Use

With [the dnix input available](../../README.md#use-a-module), add this module to your NixOS container configuration:

```nix
{ inputs, ... }: {
  imports = [ inputs.dnix.nixosModules.guest ];
  dnix.guest = {
    adminUser = "admin";
    authorizedKeyFiles = [ ./admin.pub ];
  };
}
```

Supply `dnix.guest.authorizedKeyFiles` with your public key files before deployment. Root receives those keys; setting `adminUser` also creates a normal wheel user with the same keys and passwordless sudo. SSH password authentication is disabled.

`workUser` adds a normal user with the same keys and no sudo, for work the admin must not run, such as a coding agent. Its user services keep running while it is logged out. An evaluation fails if that user ends up in `wheel`.

## Container and deployment boundaries

The module imports nixpkgs' `proxmox-lxc` base, manages the hostname, and requests DHCP on `eth0`. Network-online waits for IPv4. It sets the platform to `x86_64-linux` and the NixOS state version to `26.05`.

The module does not create the container or set anything in Proxmox. The node, container id, MAC address, sizing, devices, mounts and id map belong to the consumer's deployment tooling, which declares what it needs.


The store is the container's own, so the module runs Nix's GC weekly (Monday 00:00, keeping 14 days) and store optimisation on Monday at 01:00, which nixpkgs' container profile leaves off for a store shared with the host. A plain `nix.optimise.automatic = false` turns it off. On a node with [`trim.enable`](../node/README.md#storage), the trim that follows hands what both freed back to the thin pool.

See [the option definitions](default.nix) for the users and keys, Nix settings and container configuration.

The `ai-nixos` check evaluates this module together with the AI module.
