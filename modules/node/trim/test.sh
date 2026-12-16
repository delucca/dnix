#!/usr/bin/env bash
# Drives the trim against a stub `pct` that lists containers, records every call, and trims, fails,
# warns or hangs per container.
set -euo pipefail

trim_script=$1
fail=0
work=""
rc=0

setup() {
  work=$(mktemp -d)
  mkdir -p "$work/bin"
  printf 'VMID       Status     Lock         Name\n' > "$work/list"
  : > "$work/calls" "$work/broken" "$work/silent" "$work/slow"
  echo 0 > "$work/list.rc"
  cat > "$work/bin/pct" <<EOF
#!$(command -v bash)
echo "\$*" >> "$work/calls"
case "\$1" in
  list) cat "$work/list"; exit "\$(cat "$work/list.rc")";;
  fstrim)
    grep -qx "\$2" "$work/broken" && { echo "CT is locked (backup)" >&2; exit 2; }
    grep -qx "\$2" "$work/slow" && { touch "$work/started"; sleep 30; }
    grep -qx "\$2" "$work/silent" && { echo "WARN: mount failed"; exit 0; }
    echo "/var/lib/lxc/\$2/rootfs/: 1 GiB (1073741824 bytes) trimmed"
    ;;
esac
EOF
  chmod +x "$work/bin/pct"
  PATH="$work/bin:$PATH"
}

ct() { printf '%-10s %-10s %-12s %s\n' "$1" "$2" "${3:-}" "ct$1" >> "$work/list"; }

run() {
  rc=0
  bash -uo pipefail "$trim_script" > "$work/out" 2>&1 || rc=$?
}

check() {
  if [ "$2" = "$3" ]; then
    printf '  ok   %s\n' "$1"
  else
    printf '  FAIL %s\n    want: %s\n    got:  %s\n' "$1" "$2" "$3" >&2
    fail=1
  fi
}

calls() { grep -v '^list$' "$work/calls" | tr '\n' ',' | sed 's/,$//'; }

echo "trim"

setup
ct 101 running; ct 102 stopped; ct 103 running backup; ct 104 paused; ct 105 running
run
check "trims every running container, locked or not" "fstrim 101,fstrim 103,fstrim 105" "$(calls)"
check "succeeds when every trim does" 0 "$rc"

setup
ct 101 running; ct 102 running
echo 101 > "$work/broken"
run
check "a refused trim does not stop the others" "fstrim 101,fstrim 102" "$(calls)"
check "a refused trim fails the run" 1 "$rc"

setup
ct 101 running
echo 101 > "$work/silent"
run
check "pct exiting 0 with no trimmed line fails the run" 1 "$rc"

setup
ct 101 running
echo 1 > "$work/list.rc"
run
check "an unreadable list trims nothing" "" "$(calls)"
check "an unreadable list fails the run" 1 "$rc"

setup
run
check "no containers is a success" 0 "$rc"

setup
ct 101 running; ct 102 running
echo 101 > "$work/slow"
bash -uo pipefail "$trim_script" > "$work/out" 2>&1 &
pid=$!
for _ in $(seq 50); do [ -e "$work/started" ] && break; sleep 0.1; done
kill -TERM "$pid"
rc=0
wait "$pid" || rc=$?
check "a stopped run releases the lock of the container in flight" "fstrim 101,unlock 101" "$(calls)"
check "a stopped run fails" 1 "$rc"

exit "$fail"
