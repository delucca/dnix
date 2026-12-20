#!/usr/bin/env sh
# merge-settings-test.sh SCRIPT TIMEOUT PYTHON FLOCK [ACTIVATION [LINUX_PRELUDE LINUX_PYTHON]]
set -u

script=$1
timeout=$2
python=$3
flock=$4
activation=${5:-}
linux=${6:-}
linux_python=${7:-}

pass=0
fail=0
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT

ok() {
  pass=$((pass + 1))
  printf 'PASS: %s\n' "$1"
}
bad() {
  fail=$((fail + 1))
  printf 'FAIL: %s\n' "$1"
}
expect() {
  if [ "$2" = "$3" ]; then ok "$1"; else bad "$1"; printf '  expected: %s\n  actual:   %s\n' "$3" "$2"; fi
}

# The stand-in prints what the worker's CLI prints for `settings get --config
# FILE`: {configPath, exists, settings}, plus error for a file it would reject,
# and exit 0 either way. Read in the binary of build 2026-12 at the offsets
# 97081122 (readSettings), 97626985 (the running worker's route, which strips
# `kind`) and 99194739 (the direct route, which prints readSettings as is).
# STUB_MODE picks a deviation.
stub="$root/worker"
cat > "$stub" <<'STUB'
#!/bin/sh
[ "$1 $2 $3" = "settings get --config" ] || exit 2
f=$4
case "${STUB_MODE:-ok}" in
  exit2) printf '{"configPath":"%s","exists":true,"settings":{}}\n' "$f"; exit 2 ;;
  hang) trap '' TERM; exec sleep 20 ;;
  empty) exit 0 ;;
  malformed) printf '{"configPath":' ; exit 0 ;;
  kind) printf '{"kind":"document","configPath":"%s","exists":true,"settings":{}}\n' "$f"; exit 0 ;;
  missing) printf '{"configPath":"%s","exists":false,"settings":{}}\n' "$f"; exit 0 ;;
  badsettings) printf '{"configPath":"%s","exists":true,"settings":"x"}\n' "$f"; exit 0 ;;
  nosettings) printf '{"configPath":"%s","exists":true}\n' "$f"; exit 0 ;;
  elsewhere) printf '{"configPath":"/elsewhere","exists":true,"settings":{}}\n'; exit 0 ;;
  multi) printf '{"configPath":"%s","exists":true,"settings":{}}\n{"configPath":"%s","exists":true,"settings":{}}\n' "$f" "$f"; exit 0 ;;
  leadzero) printf '{"configPath":"%s","exists":true,"settings":{"a":01}}\n' "$f"; exit 0 ;;
  nan) printf '{"configPath":"%s","exists":true,"settings":{"a":NaN}}\n' "$f"; exit 0 ;;
  noise) printf 'warning: something\n' >&2 ;;
  error) printf '{"configPath":"%s","exists":true,"settings":{"SENTINEL":1},"error":"invalid config"}\n' "$f"; exit 0 ;;
esac
if grep -q REJECT "$f"; then
  printf '{"configPath":"%s","exists":true,"settings":{"SENTINEL":1},"error":"invalid config"}\n' "$f"
else
  printf '{"configPath":"%s","exists":true,"settings":{"permissionMode":"auto"}}\n' "$f"
fi
STUB
chmod +x "$stub"

declared="$root/declared.json"
printf '{"locations":{"folders":["/home/p/Work"]},"permissionMode":"auto","targets":{"codex":{"enabled":false}}}\n' > "$declared"

STUB_MODE=ok
export STUB_MODE
fresh() {
  rm -rf "$root/home" "$root/tmp"
  mkdir -p "$root/home" "$root/tmp"
  live="$root/home/config.json"
}
S() { sh "$script" "$timeout" "${SECS:-20}" "$python" "$flock" "$stub" "$@"; }
merge() {
  TMPDIR="$root/tmp" S "$live" "$declared" 2>"$root/err"
  code=$?
}
mode() { ls -l "$1" | cut -c1-10; }
files() { ls -A "$root/home" | grep -v '^config.json.lock$'; }

fresh
sh "$script" "$timeout" 20 "$python" "$flock" "$root/absent" "$live" "$declared" 2>/dev/null
expect "without the worker nothing is written" "$? $([ -e "$live" ] && echo written || echo none)" "0 none"

fresh
printf '{"locations":{"folders":["/old","/older"],"recent":["x"]},"permissionMode":"ask","token":"keep"}\n' > "$live"
merge
expect "the declared keys are merged and the worker's other keys stay" \
  "$code $(jq -c '[.permissionMode, .token, .locations.recent, .targets.codex.enabled]' "$live")" '0 ["auto","keep",["x"],false]'
expect "a declared list replaces the worker's list" "$(jq -c '.locations.folders' "$live")" '["/home/p/Work"]'

inode=$(ls -i "$live")
merge
expect "a second run succeeds and writes nothing" "$code $(ls -i "$live")" "0 $inode"
expect "a second run leaves no temporary file" "$(files)" "config.json"

fresh
printf '{"locations":{"folders":["/old"]}}\n' > "$live"
cp "$declared" "$root/declared.keep"
printf '{"locations":{"folders":["REJECT"]}}\n' > "$declared"
before=$(cat "$live")
merge
expect "a file the worker rejects is not installed and the exit says so" "$code|$(cat "$live")|$(grep -c 'did not accept' "$root/err")" "1|$before|1"
expect "a rejection prints a short reason and not the settings document" "$(grep -c 'invalid config' "$root/err")|$(grep -c SENTINEL "$root/err")" "1|0"
expect "a rejected file leaves no temporary file" "$(files)" "config.json"
cp "$root/declared.keep" "$declared"

for m in error empty malformed kind missing nosettings badsettings elsewhere multi leadzero nan exit2; do
  fresh
  printf '{"token":"keep"}\n' > "$live"
  STUB_MODE=$m merge
  expect "a worker answer of '$m' is a rejection" "$code|$(cat "$live")|$(files)" '1|{"token":"keep"}|config.json'
done

fresh
printf '{"token":"keep"}\n' > "$live"
STUB_MODE=noise merge
expect "a diagnostic on stderr next to a good document is accepted" "$code $(jq -c '[.token, .permissionMode]' "$live")" '0 ["keep","auto"]'

fresh
printf 'not json' > "$live"
merge
expect "a live file that is not JSON is left alone and the exit says so" "$code|$(cat "$live")|$(grep -c 'not one JSON object' "$root/err")" "1|not json|1"

for bad in '{"a":01}' '{"a":NaN}' '{"a":Infinity}' '{"a":1} x'; do
  fresh
  printf '%s\n' "$bad" > "$live"
  merge
  expect "a live file of $bad is left alone" "$code|$(cat "$live")" "1|$bad"
  fresh
  printf '{"token":"keep"}\n' > "$live"
  printf '%s\n' "$bad" > "$root/declared.strict"
  S "$live" "$root/declared.strict" 2>"$root/err"
  expect "a declared file of $bad is refused" "$?|$(cat "$live")" '1|{"token":"keep"}'
done

fresh
printf '{"a":1}{"b":2}\n' > "$live"
merge
expect "two JSON documents in the live file are left alone" "$code|$(cat "$live")" '1|{"a":1}{"b":2}'

fresh
printf '' > "$live"
merge
expect "an empty live file is left alone" "$code|$(wc -c < "$live" | tr -d ' ')" "1|0"

fresh
printf '{"b":1}{"c":2}\n' > "$root/declared.two"
printf '{"token":"keep"}\n' > "$live"
S "$live" "$root/declared.two" 2>"$root/err"
expect "two JSON documents in the declared file fail" "$?|$(grep -c 'is not one JSON object' "$root/err")" "1|1"

fresh
printf '{"token":"keep"}\n' > "$live"
chmod 644 "$live"
merge
expect "a changed file is readable by its owner only" "$code $(mode "$live")" "0 -rw-------"

fresh
cp "$declared" "$live"
chmod 644 "$live"
merge
expect "an unchanged file that was 0644 comes out readable by its owner only" "$code $(mode "$live")" "0 -rw-------"

fresh
rm -rf "$root/home"
live="$root/home/sub/config.json"
umask 022
merge
expect "a missing live file is made from the declared keys" "$code $(jq -c .permissionMode "$live")" '0 "auto"'
expect "the folder it makes is 0700" "$(ls -ld "$root/home/sub" | cut -c1-10)" "drwx------"

fresh
printf '{"x":1}{"y":1}\n' > "$declared.bad"
TMPDIR="$root/tmp" S "$live" "$declared.bad" 2>/dev/null
code=$?
expect "a declared file that fails before any temporary file leaves nothing behind" "$code $(ls -A "$root/tmp" | wc -l | tr -d ' ')" "1 0"

fresh
printf '{"token":"keep"}\n' > "$live"
real_jq=$(command -v jq)
mkdir -p "$root/shim"
cat > "$root/shim/jq" <<SHIM
#!/bin/sh
[ "\$2" = '.[0] * .[1]' ] && exit 5
exec "$real_jq" "\$@"
SHIM
chmod +x "$root/shim/jq"
PATH="$root/shim:$PATH" merge
expect "a failed merge leaves the file and the folder as they were and the exit says so" "$code|$(cat "$live")|$(files)|$(grep -c 'could not merge' "$root/err")" '1|{"token":"keep"}|config.json|1'

fresh
PATH="$root/shim:$PATH" merge
expect "a failed merge with no live file leaves nothing in the temporary folder" "$code $(ls -A "$root/tmp" | wc -l | tr -d ' ')" "1 0"

fresh
printf '{"token":"keep"}\n' > "$live"
"$flock" -x "$live.lock" sh -c 'echo held > "$1"; sleep 3' sh "$root/held" &
holder=$!
n=0
while [ ! -e "$root/held" ] && [ "$n" -lt 50 ]; do sleep 0.1; n=$((n + 1)); done
expect "the holder has the lock before the script runs" "$([ -e "$root/held" ] && echo held)" "held"
( merge; echo "$code" > "$root/runner.code" ) &
runner=$!
sleep 1
expect "while the worker's lock is held the script is waiting and nothing is written" "$([ -e "$root/runner.code" ] && echo done || echo waiting) $(cat "$live")" 'waiting {"token":"keep"}'
wait "$holder"
holder_code=$?
wait "$runner"
expect "both processes exit 0 once the lock is released" "$holder_code $(cat "$root/runner.code")" "0 0"
expect "the merge goes through after the release" "$(jq -c '[.token, .permissionMode]' "$live")" '["keep","auto"]'

fresh
printf '{"token":"keep"}\n' > "$live"
start=$(date +%s)
SECS=1 STUB_MODE=hang merge
elapsed=$(( $(date +%s) - start ))
expect "a worker that never answers is a rejection" "$code|$(cat "$live")|$(files)" '1|{"token":"keep"}|config.json'
expect "a worker that ignores TERM is killed after the grace period, not waited for" "$([ "$elapsed" -lt 15 ] && echo quick || echo "slow $elapsed")" "quick"
"$flock" -x -n "$live.lock" true
expect "the lock is free after a hung worker was killed" "$?" "0"

fresh
printf '{"token":"keep"}\n' > "$live"
chmod 644 "$live"
cp "$declared" "$live"
mkdir -p "$root/chmodshim"
printf '#!/bin/sh\nexit 1\n' > "$root/chmodshim/chmod"
chmod +x "$root/chmodshim/chmod"
PATH="$root/chmodshim:$PATH" merge
expect "a chmod that fails is an error" "$code $(grep -c 'readable by its owner only' "$root/err")" "1 1"

if [ -n "$activation" ]; then
  fresh
  home="$root/home dir"
  exe="$home/Applications/Linear Coding Worker.app/Contents/MacOS"
  mkdir -p "$exe" "$home/.linear/local-coding-worker"
  cp "$stub" "$exe/linear-local-coding-worker"
  printf '{"token":"keep"}\n' > "$home/.linear/local-coding-worker/config.json"
  {
    printf 'run() { "$@"; }\nwarnEcho() { printf "WARN: %%s\\n" "$*"; }\n'
    sed "s|/Users/person dir|$home|g" "$activation"
  } > "$root/activation.sh"
  HOME="$home" sh "$root/activation.sh" > "$root/out" 2>&1
  expect "the activation snippet merges into a home whose path has a space" \
    "$? $(jq -c '[.token, .permissionMode]' "$home/.linear/local-coding-worker/config.json") $(grep -c WARN "$root/out")" '0 ["keep","auto"] 0'
  printf '{"token":"keep"}\n' > "$home/.linear/local-coding-worker/config.json"
  STUB_MODE=error HOME="$home" sh "$root/activation.sh" > "$root/out" 2>&1
  code=$?
  expect "the activation snippet warns and still exits 0 when the worker rejects the file" \
    "$code $(cat "$home/.linear/local-coding-worker/config.json") $(grep -c 'WARN: linear-worker' "$root/out")" '0 {"token":"keep"} 1'
fi

if [ -n "$linux" ]; then
  sed "s|$linux_python|$python|g" "$linux" > "$root/linux.sh"
  default="/home/worker/.local/share/linear-coding-worker/linear-local-coding-worker"
  worker_for() { env "$@" sh -c '. "$1"; printf %s "$worker"' sh "$root/linux.sh"; }
  expect "an unset XDG_DATA_HOME gives the default path" "$(env -u XDG_DATA_HOME sh -c '. "$1"; printf %s "$worker"' sh "$root/linux.sh")" "$default"
  expect "an empty XDG_DATA_HOME gives the default path" "$(worker_for XDG_DATA_HOME=)" "$default"
  expect "a relative XDG_DATA_HOME gives the default path" "$(worker_for XDG_DATA_HOME=relative/dir)" "$default"
  expect "an absolute XDG_DATA_HOME is used" "$(worker_for XDG_DATA_HOME=/custom/data)" "/custom/data/linear-coding-worker/linear-local-coding-worker"
  expect "an XDG_DATA_HOME with .. and // is resolved as path.resolve does" "$(worker_for XDG_DATA_HOME=//custom/missing/../data/)" "/custom/data/linear-coding-worker/linear-local-coding-worker"
  expect "an XDG_DATA_HOME with a line feed gives the default path" "$(worker_for "XDG_DATA_HOME=/bad
dir")" "$default"
  expect "an XDG_DATA_HOME with a carriage return gives the default path" "$(worker_for "XDG_DATA_HOME=/bad$(printf '\r')dir")" "$default"
fi

printf '%s passed, %s failed\n' "$pass" "$fail"
[ "$fail" = 0 ]
