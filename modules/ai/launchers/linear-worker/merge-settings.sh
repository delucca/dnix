#!/bin/sh
# merge-settings.sh TIMEOUT SECONDS PYTHON FLOCK WORKER LIVE DECLARED
#
# Needs jq on PATH. jq reads numbers like 01 and NaN that the worker's JSON.parse
# refuses, so PYTHON checks that every file and answer is strict JSON first. The worker takes an exclusive flock on LIVE.lock around
# each change of LIVE, so the whole read, merge, check and rename holds it too.
set -u

relock=1
[ "${1:-}" != --locked ] || { relock=; shift; }
timeout=$1
seconds=$2
python=$3
flock=$4
worker=$5
live=$6
declared=$7

[ -x "$worker" ] || exit 0

tmp=
scratch=
cleanup() { rm -f "$tmp" "$scratch"; }
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

fail() {
  printf 'linear-worker: %s\n' "$1" >&2
  exit 1
}

umask 077
dir=$(dirname "$live")
mkdir -p "$dir" || fail "could not create $dir"

if [ -n "$relock" ]; then
  exec "$flock" -x -w 30 "$live.lock" "$0" --locked "$timeout" "$seconds" "$python" "$flock" "$worker" "$live" "$declared"
fi

strict='
import json, sys
def refuse(constant): raise ValueError(constant)
decoder = json.JSONDecoder(parse_constant=refuse)
text, i = sys.stdin.read(), 0
while True:
    while i < len(text) and text[i] in " \t\n\r": i += 1
    if i == len(text): break
    _, i = decoder.raw_decode(text, i)
'
strict_json() { "$python" -I -c "$strict" 2>/dev/null; }

one_object='length == 1 and (.[0] | type == "object")'
{ strict_json < "$declared" && jq -e -s "$one_object" "$declared" >/dev/null 2>&1; } || fail "$declared is not one JSON object"

if [ -e "$live" ]; then
  { strict_json < "$live" && jq -e -s "$one_object" "$live" >/dev/null 2>&1; } || fail "$live is not one JSON object, left alone"
  base=$live
else
  scratch=$(mktemp) || fail "could not make a temporary file"
  printf '{}\n' > "$scratch"
  base=$scratch
fi

tmp=$(mktemp "$dir/.config.json.XXXXXX") || fail "could not make a temporary file in $dir"
# jq's * merges objects key by key and replaces an array whole.
jq -s '.[0] * .[1]' "$base" "$declared" > "$tmp" || fail "could not merge $declared into $live"

if [ -e "$live" ] && [ "$(jq -S . "$tmp")" = "$(jq -S . "$live")" ]; then
  chmod 600 "$live" || fail "could not make $live readable by its owner only"
  exit 0
fi

# The CLI prints {configPath, exists, settings}, plus error for a file it would
# reject, and exits 0 either way. A hung worker must not hold the lock forever.
real="$(cd "$dir" && pwd -P)/$(basename "$tmp")"
answer=$("$timeout" -k 5 "$seconds" "$worker" settings get --config "$tmp" 2>/dev/null) || fail "the worker did not answer or failed, $live left alone"
{ printf '%s' "$answer" | strict_json && printf '%s' "$answer" | jq -e -s --arg a "$tmp" --arg b "$real" \
  'length == 1 and (.[0] | type == "object" and keys == ["configPath","exists","settings"] and .exists == true and (.configPath == $a or .configPath == $b) and (.settings | type == "object"))' \
  >/dev/null 2>&1; } \
  || fail "the worker did not accept the merged settings, $live left alone: $(printf '%s' "$answer" | jq -rs 'if length == 1 then (.[0].error? // "no settings document") else "not one document" end' 2>/dev/null | head -n 1 | cut -c1-200)"

mv "$tmp" "$live" || fail "could not replace $live"
tmp=
