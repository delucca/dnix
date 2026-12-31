#!/usr/bin/env bash
# Drives the idle check against stub `qm`, `pct` and `systemctl`, and a throwaway cgroup tree, run
# folder and uptime file. The stub systemctl records every call.
set -euo pipefail

check_script=$1
fail=0
work=""
rc=0

setup() {
  work=$(mktemp -d)
  export CGROUP="$work/cgroup" RUN="$work/run" UPTIME="$work/uptime" AFTER=900 CONTAINERS="103" UNITS="ci-job.service other.service"
  mkdir -p "$CGROUP/system.slice" "$work/bin"
  echo "1000.50 2000.00" > "$UPTIME"
  : > "$work/calls"
  printf '      VMID NAME                 STATUS     MEM(MB)    BOOTDISK(GB) PID\n' > "$work/qm.out"
  printf 'VMID       Status     Lock         Name\n' > "$work/pct.out"
  echo 0 > "$work/qm.rc"
  echo 0 > "$work/pct.rc"
  for tool in qm pct; do
    printf '#!%s\ncat "%s/%s.out"\nexit "$(cat "%s/%s.rc")"\n' "$(command -v bash)" "$work" "$tool" "$work" "$tool" > "$work/bin/$tool"
  done
  printf '#!%s\necho "$*" >> "%s/calls"\n' "$(command -v bash)" "$work" > "$work/bin/systemctl"
  chmod +x "$work/bin/"*
  PATH="$work/bin:$PATH"
}

vm() { printf '%10s %-20s %-10s %7s %15s %s\n' "$1" "vm$1" "$2" 4096 32 0 >> "$work/qm.out"; }

# A container as Proxmox lists it, with a nix-daemon of its own and the given number of its processes.
ct() {  # <id> <status> [daemon processes]
  printf '%-10s %-10s %-12s %s\n' "$1" "$2" "" "ct$1" >> "$work/pct.out"
  [ "$2" = running ] || return 0
  local d="$CGROUP/lxc/$1/ns/system.slice/nix-daemon.service"
  mkdir -p "$d"
  seq 1 "${3:-1}" > "$d/cgroup.procs"
}

session_in() {  # <cgroup root> <processes>
  local d="$1/user.slice/user-1000.slice/session-3.scope"
  mkdir -p "$d"
  printf '%s' "$2" > "$d/cgroup.procs"
}

unit_in() {  # <container> <slice> <unit> <populated: 0 or 1>
  local d="$CGROUP/lxc/$1/ns/$2/$3"
  mkdir -p "$d"
  : > "$d/cgroup.procs"
  printf 'populated %s\nfrozen 0\n' "$4" > "$d/cgroup.events"
}

last_busy() { mkdir -p "$RUN"; echo "$1" > "$RUN/last-busy"; }
now() { echo "$1.00 2000.00" > "$UPTIME"; }

run() {
  rc=0
  bash -euo pipefail "$check_script" > "$work/out" 2>&1 || rc=$?
}

check() {
  if [ "$2" = "$3" ]; then
    printf '  ok   %s\n' "$1"
  else
    printf '  FAIL %s\n    want: %s\n    got:  %s\n' "$1" "$2" "$3" >&2
    fail=1
  fi
}

state() { cat "$RUN/state"; }
poweroffs() { grep -c '^poweroff$' "$work/calls" || true; }
recorded() { cat "$RUN/last-busy"; }

echo "first run, no record"
setup
run
check "exit 0" 0 "$rc"
check "no poweroff" 0 "$(poweroffs)"
check "record written at uptime" 1000 "$(recorded)"
check "state" "idle 0 of 900" "$(state)"

echo "idle below the limit, then past it"
setup
last_busy 100
now 999
run
check "no poweroff at 899 s" 0 "$(poweroffs)"
check "state counts" "idle 899 of 900" "$(state)"
check "record kept" 100 "$(recorded)"
now 1000
run
check "poweroff once at 900 s" 1 "$(poweroffs)"
check "logged" "idle 900 of 900: powering off" "$(tail -1 "$work/out")"

echo "a running VM"
setup
last_busy 100
now 5000
vm 101 running
vm 102 stopped
run
check "no poweroff" 0 "$(poweroffs)"
check "state names the VM" "busy: vm 101 running" "$(state)"
check "clock restarts from this run" 5000 "$(recorded)"
setup
last_busy 100
now 5000
vm 101 paused
run
check "a paused VM is busy" "busy: vm 101 paused" "$(state)"

echo "qm and pct failing"
setup
last_busy 100
now 5000
echo 1 > "$work/qm.rc"
run
check "qm failing is busy" "busy: qm unreadable" "$(state)"
check "no poweroff on qm" 0 "$(poweroffs)"
setup
last_busy 100
now 5000
echo 1 > "$work/pct.rc"
run
check "pct failing is busy" "busy: pct unreadable" "$(state)"
check "no poweroff on pct" 0 "$(poweroffs)"

echo "a running container outside the list"
setup
last_busy 100
now 5000
ct 104 running
run
check "busy" "busy: ct 104 running" "$(state)"
check "no poweroff" 0 "$(poweroffs)"
setup
last_busy 100
now 5000
ct 10 running
run
check "an id inside a listed one is still outside" "busy: ct 10 running" "$(state)"

echo "the listed container"
setup
last_busy 100
now 5000
ct 103 running 1
run
check "one daemon process and no session is idle" "idle 4900 of 900" "$(state)"
check "and powers off" 1 "$(poweroffs)"
setup
last_busy 100
now 5000
ct 103 running 2
run
check "two daemon processes is busy" "busy: ct 103 nix-daemon" "$(state)"
check "no poweroff on a client" 0 "$(poweroffs)"
setup
last_busy 100
now 5000
ct 103 running
session_in "$CGROUP/lxc/103/ns" 4242
run
check "a populated session scope is busy" "busy: ct 103 session" "$(state)"
setup
last_busy 100
now 5000
ct 103 running
session_in "$CGROUP/lxc/103/ns" ""
run
check "an empty scope is idle" "idle 4900 of 900" "$(state)"
setup
last_busy 100
now 5000
ct 103 running
rm -r "$CGROUP/lxc/103/ns/system.slice"
mkdir -p "$CGROUP/lxc/103/ns"
run
check "running without ns/system.slice is busy" "busy: ct 103 unreadable" "$(state)"
check "no poweroff when unreadable" 0 "$(poweroffs)"
setup
last_busy 100
now 5000
ct 103 stopped
run
check "a stopped listed container is no reason" "idle 4900 of 900" "$(state)"
setup
last_busy 100
now 5000
ct 103 running
mkdir -p "$CGROUP/lxc/103/ns/user.slice/user-1000.slice/user@1000.service"
echo 4343 > "$CGROUP/lxc/103/ns/user.slice/user-1000.slice/user@1000.service/cgroup.procs"
run
check "the container's user manager alone is idle" "idle 4900 of 900" "$(state)"

echo "a named unit in the listed container"
for slice in system.slice user.slice; do
  setup
  last_busy 100
  now 5000
  ct 103 running
  unit_in 103 "$slice" ci-job.service 1
  run
  check "running in $slice is busy" "busy: ct 103 ci-job.service" "$(state)"
  check "no poweroff under it" 0 "$(poweroffs)"
done
setup
last_busy 100
now 5000
ct 103 running
unit_in 103 user.slice ci-job.service 0
unit_in 103 system.slice docker.service 1
run
check "one that ended is idle, and so is a unit nobody named" "idle 4900 of 900" "$(state)"
setup
last_busy 100
now 5000
ct 103 running
unit_in 103 user.slice ci-job.service 1
export UNITS=""
run
check "with no unit named, none is a reason" "idle 4900 of 900" "$(state)"

echo "a session on the node"
setup
last_busy 100
now 5000
session_in "$CGROUP" 777
run
check "busy" "busy: session" "$(state)"
check "no poweroff" 0 "$(poweroffs)"
setup
last_busy 100
now 5000
rmdir "$CGROUP/system.slice"
run
check "no system.slice is busy" "busy: sessions unreadable" "$(state)"
setup
last_busy 100
now 5000
mkdir -p "$CGROUP/user.slice/user-1000.slice/user@1000.service"
echo 888 > "$CGROUP/user.slice/user-1000.slice/user@1000.service/cgroup.procs"
run
check "the node's user manager alone is idle" "idle 4900 of 900" "$(state)"

echo "the hold file"
setup
last_busy 100
now 5000
vm 101 running
mkdir -p "$RUN"
touch "$RUN/hold"
run
check "state lists it with the other reasons" "busy: hold; vm 101 running" "$(state)"
check "no poweroff" 0 "$(poweroffs)"
setup
last_busy 100
now 5000
mkdir -p "$RUN"
touch "$RUN/hold"
run
check "alone it is busy" "busy: hold" "$(state)"

echo "an unreadable uptime"
setup
last_busy 100
echo garbage > "$UPTIME"
run
check "busy" "busy: uptime unreadable" "$(state)"
check "no poweroff" 0 "$(poweroffs)"

[ "$fail" -eq 0 ] || { echo "pve-idle: failures above" >&2; exit 1; }
echo "pve-idle: all cases pass"
