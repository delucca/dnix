#!/usr/bin/env bash
# Drives the health report's storage readings against stub `df`, `lvs` and `journalctl` that record
# their arguments, and a stub ha-mqtt that records every state it is given.
set -euo pipefail

report_script=$1
fail=0
work=""

setup() {
  work=$(mktemp -d)
  mkdir -p "$work/bin"
  : > "$work/states" "$work/args"
  printf '     Avail\n45097156608\n' > "$work/df.out"
  printf '  52.59  2.71\n' > "$work/lvs.out"
  echo 0 > "$work/df.rc"
  echo 0 > "$work/lvs.rc"
  for tool in df lvs; do
    printf '#!%s\necho "%s $*" >> "%s/args"\ncat "%s/%s.out"\nexit "$(cat "%s/%s.rc")"\n' \
      "$(command -v bash)" "$tool" "$work" "$work" "$tool" "$work" "$tool" > "$work/bin/$tool"
  done
  printf '#!%s\nexit 0\n' "$(command -v bash)" > "$work/bin/journalctl"
  printf '#!%s\n[ "$1" = state ] && echo "$2 ${3:-}" >> "%s/states"\nexit 0\n' "$(command -v bash)" "$work" > "$work/ha-mqtt"
  chmod +x "$work/bin/"* "$work/ha-mqtt"
  PATH="$work/bin:$PATH"
  export HA_MQTT="$work/ha-mqtt" NIC=eth0 THIN_POOL=pve/data
}

run() { bash -uo pipefail "$report_script" > "$work/out" 2>&1; }

state() { awk -v k="$1" '$1 == k { print $2 }' "$work/states"; }
heartbeats() { grep -c '^heartbeat ' "$work/states" || true; }

check() {
  if [ "$2" = "$3" ]; then
    printf '  ok   %s\n' "$1"
  else
    printf '  FAIL %s\n    want: %s\n    got:  %s\n' "$1" "$2" "$3" >&2
    fail=1
  fi
}

echo "health"

setup
run
check "root free in GiB" "42.0" "$(state root_free)"
check "thin pool data" "52.59" "$(state thin_pool_data)"
check "thin pool metadata" "2.71" "$(state thin_pool_metadata)"
check "df asked for the root's available bytes" "df -B1 --output=avail /" "$(grep '^df ' "$work/args")"
check "lvs asked for the pool's data then metadata" \
  "lvs --noheadings --nosuffix -o data_percent,metadata_percent pve/data" "$(grep '^lvs ' "$work/args")"
check "heartbeat still goes out" "1" "$(heartbeats)"

setup
THIN_POOL="" run
check "no pool configured, no pool reading" "" "$(state thin_pool_data)"
check "no pool configured, lvs not run" "" "$(grep '^lvs ' "$work/args" || true)"
check "no pool configured, root free still read" "42.0" "$(state root_free)"

setup
echo 5 > "$work/lvs.rc"
run
check "a failing lvs publishes nothing, even with output" "" "$(state thin_pool_data)$(state thin_pool_metadata)"
check "a failing lvs keeps the heartbeat" "1" "$(heartbeats)"

setup
printf '  52.59\n' > "$work/lvs.out"
run
check "one value from lvs publishes neither" "" "$(state thin_pool_data)$(state thin_pool_metadata)"

setup
printf '  52.59  2.71  9.00\n' > "$work/lvs.out"
run
check "a third value from lvs publishes neither" "" "$(state thin_pool_data)$(state thin_pool_metadata)"

setup
printf '  52,59  2,71\n' > "$work/lvs.out"
run
check "a value that is no number publishes nothing" "" "$(state thin_pool_data)$(state thin_pool_metadata)"

setup
echo 1 > "$work/df.rc"
run
check "a failing df publishes no root free" "" "$(state root_free)"

setup
printf '     Avail\n-\n' > "$work/df.out"
run
check "a df value that is no number publishes nothing" "" "$(state root_free)"
check "a bad df keeps the heartbeat" "1" "$(heartbeats)"

exit "$fail"
