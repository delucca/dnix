# guest

Provide a NixOS base for an x86_64 Proxmox LXC container, with SSH, DHCP and optional administrator access.
Importing the module activates it; there is no `dnix.guest.enable` switch, and it does not configure a QEMU VM.

## Use

With [the dnix input available](../../README.md#use-a-module), add this module to your NixOS container configuration:

```nix
{ inputs, ... }: {
  imports = [ inputs.dnix.nixosModules.guest ];
  dnix.guest = {
    node = "example-node";
    vmid = 105;
    hwaddr = "02:00:00:00:00:01";
  };
}
```

Supply `dnix.guest.authorizedKeyFiles` with your public key files before deployment. Root receives those keys; setting `adminUser` also creates a normal wheel user with the same keys and passwordless sudo. SSH password authentication is disabled.

`workUser` adds a normal user with the same keys and no sudo, for work the admin must not run, such as a coding agent. Its user services keep running while it is logged out. An evaluation fails if that user ends up in `wheel`.

## Container and deployment boundaries

The module imports nixpkgs' `proxmox-lxc` base, manages the hostname, and requests DHCP on `eth0`. Network-online waits for IPv4. It sets the platform to `x86_64-linux` and the NixOS state version to `26.05`.

`node`, `vmid`, `hwaddr`, resource sizing, devices, mounts and `idmap` are metadata for the consumer's deployment tooling. The module does not create the container or apply that metadata to Proxmox. The consumer owns provisioning and deployment.

`idmap` gives a container more ids than the node's default map, for example for rootless containers inside the guest. Each entry is one `lxc.idmap` value as the container's file holds it, without the key, such as `u 65536 400000 65536` and `g 65536 400000 65536`. The entries extend the default map and do not replace it, so the deployment writes the default map's own lines with them. The node must also allow each host range to its root user in its `/etc/subuid` and `/etc/subgid`; the module writes neither file. A backup taken under the old map needs care to restore once the map has changed.

The store is the container's own, so the module runs Nix's GC weekly (Monday 00:00, keeping 14 days) and store optimisation on Monday at 01:00, which nixpkgs' container profile leaves off for a store shared with the host. A plain `nix.optimise.automatic = false` turns it off. On a node with [`trim.enable`](../node/README.md#storage), the trim that follows hands what both freed back to the thin pool.

See [the option definitions](default.nix) for the metadata fields, default sizing, Nix settings and container configuration.

The `ai-nixos` check evaluates this module together with the AI module.
