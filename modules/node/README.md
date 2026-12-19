# node

Add backup hooks, health and storage reporting, container trim, power tuning, idle shutdown and GPU handoff to a Proxmox node managed through system-manager.
Although exported as `nixosModules.node`, this module targets Debian-based Proxmox: it disables userborn and sets `x86_64-linux`. It is not a NixOS host base.

## Use

Import the module into your consumer's `system-manager.lib.makeSystemConfig` module list. There is no top-level enable switch; services are opt-in.
With [the dnix input available](../../README.md#use-a-module), a minimal module is:

```nix
{ inputs, ... }: {
  imports = [ inputs.dnix.nixosModules.node ];
  dnix.node = {
    ssh = "root@example-node";
    sudoPasswordRef = "consumer-defined-reference";
  };
}
```

The SSH destination and password reference are metadata for consumer deployment tooling. This repository does not resolve that reference or deploy the node.
See [the option definitions](default.nix) for service settings. Backup sensors and health reporting also need the [observability module](../observability/README.md), broker configuration and `dnix.node.area`.

## Backups

Configure each relevant vzdump job to use `/etc/vzdump-hook`. The module installs that dispatcher when at least one child hook is configured. It runs all children and exits successfully even when a child fails, so reporting or offsite errors do not abort a local backup.

`backup.observability.enable` requires `backup.disk`; the consumer must supply its systemd mount unit. Backup sensors report outcomes and archive sizes. Only a completed job advances `last_run`, so an abort eventually makes that heartbeat unavailable.

`backup.offsite.<name>` copies one guest's archive and log through rclone on the configured storage and ISO weekday. Supply the runtime `rcloneConfig` file yourself. Storage defaults to `backup.disk.storage`; set it explicitly when no backup disk is configured.

The [setup-s3 helper](backup/setup-s3), exported only for `aarch64-darwin`, prepares a scoped IAM user, access key, rclone crypt passwords in 1Password and a bucket lifecycle rule. It requires working AWS credentials and an authenticated `op` executable on PATH. This example uses placeholder resource names:

```sh
nix run github:delucca/dnix#setup-s3 -- \
  --bucket example-backups --region us-east-1 \
  --prefix example --op-vault Example
```

It is a dry run unless `--apply` is supplied, but still reads AWS and 1Password. The consumer provisions the node's rclone configuration from the resulting credentials.

## Idle shutdown

`idle.enable` runs a check every minute and powers the node off through `systemctl poweroff` once nothing has used it for `idle.minutes` (default 15). Guests stop gracefully and wake-on-LAN stays armed. The clock is `/proc/uptime`, so a fresh boot always gets the full wait.

The node counts as busy while any of these holds:

- `/run/pve-idle/hold` exists.
- `qm list` shows a VM that is not `stopped`.
- `pct list` shows a running container that is not in `idle.containers`.
- A container in `idle.containers` has a login session, or its `nix-daemon` has a client. Both are read from the container's cgroup on the host, so nothing runs inside the guest.
- Someone is logged in on the node.

An unreadable source is a reason to stay up: a failing `qm` or `pct`, a running listed container without its cgroup, a missing `system.slice` or an unreadable uptime. A failed check never powers off.

Every run writes `/run/pve-idle/state`, readable by anyone, with all current reasons or `idle <seconds> of <limit>`. The journal gets a line when the verdict changes and one before the poweroff. To hold the node awake, run `sudo touch /run/pve-idle/hold`; the file lives in `/run`, so the next boot clears it. Any open ssh session also holds it. Watching a node shut down over ssh opens a session each time: probe port 22 instead.

Only one thing should own the shutdown, so disable any other automation that powers the node off. A Proxmox task started from the web UI with no session, such as a restore, is not a reason yet.

## Health

`health.enable` needs `health.nic`. Every five minutes, with the first run two minutes after boot, the report publishes:

- the count of "Hardware Unit Hang" kernel warnings of this boot, whichever interface they name;
- a problem status whose attributes carry that count and the `health.nic` name, which labels the status and does not filter the count;
- the boot time and, if a hang occurred this boot, the time of the last hang;
- a heartbeat.

Only the heartbeat and the storage sensors expire after `health.expireAfter` (1200 seconds by default). The NIC and boot-time sensors keep their last value, so alert on the heartbeat going `unavailable` to catch a report that stopped.

## Storage

`trim.enable` runs `pct fstrim` on every running container on `trim.calendar` (default Monday 02:00), after the guests have started. A thin volume keeps the blocks a container frees until the host trims it, and the container cannot do that itself. The trim takes each container's lock while it runs, so keep the calendar clear of the backup jobs; a missed run is not caught up, since after an outage it would land among the backups' own catch-up runs. A container that cannot be locked, or whose trim prints no `trimmed` line, fails the unit and the others still run. A run stopped mid-trim releases the lock of the container in flight; a lock named `fstrim` found after a crash is cleared with `pct unlock <vmid>`.

With `health.enable`, the report also publishes the root filesystem's free GiB. Set `health.thinPool` to a pool such as `pve/data` to publish its data and metadata use in percent. These sensors expire after `health.expireAfter` like the heartbeat, so a reading that stops working shows as unavailable instead of keeping its last value: alert on `unavailable` as well as on the threshold. The alerts are Home Assistant automations of the consumer's own.

## GPU and host changes

`gpu.vms` shares one GPU through `hostpci0`. Configure every VM that can hold it, set `gpu.hostpci`, and allow `snippets` on Proxmox's `local` storage. Activation assigns the hookscript to listed VMs, replacing an existing hookscript setting.

The hook refuses a start while another listed VM is active. A handoff from a different listed VM schedules a full stop and start after 90 seconds, forcing a stop if graceful shutdown does not finish within 45 seconds. VM configurations record the last holder; manually assigning the card outside the list bypasses that record. See the [allocation hook](gpu/allocate.pl) and [restart helper](gpu/reprime).

`power.enable` runs powertop autotuning and selects the powersave governor; NIC and USB disk exceptions are configurable. Changes to `modprobe` files rebuild the initramfs and mark `/run/reboot-required`.

## Checks

`nix build .#checks.aarch64-darwin.node` runs the GPU hook, idle check, trim and health report scripts against stand-ins.
