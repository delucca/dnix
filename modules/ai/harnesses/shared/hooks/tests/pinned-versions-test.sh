#!/usr/bin/env sh
set -u

test_dir=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
hook="${1:-$test_dir/../check-pinned-versions.sh}"

pass=0
fail=0
deny='{"decision":"deny","reason":"Floating version detected. Pin exact versions only (no ^, ~, >=, >, latest, or *)."}'

check() {
  name=$1 want_code=$2 want_out=$3 payload=$4
  out=$(printf '%s' "$payload" | bash "$hook" 2>/dev/null)
  code=$?
  if [ "$code" = "$want_code" ] && [ "$out" = "$want_out" ]; then
    pass=$((pass + 1))
    printf 'PASS: %s\n' "$name"
  else
    fail=$((fail + 1))
    printf 'FAIL: %s\n  expected: %s %s\n  actual:   %s %s\n' "$name" "$want_code" "$want_out" "$code" "$out"
  fi
}

check "claude write blocks a caret" 2 "" \
  '{"tool_input":{"file_path":"/r/package.json","content":"{\"dependencies\":{\"a\":\"^1.2.3\"}}"}}'
check "claude write passes a pin" 0 "" \
  '{"tool_input":{"file_path":"/r/package.json","content":"{\"a\":\"1.2.3\"}"}}'
check "claude ignores other files" 0 "" \
  '{"tool_input":{"file_path":"/r/a.ts","content":"\"^1\""}}'
check "agy write denies a tilde" 0 "$deny" \
  '{"toolCall":{"name":"write_to_file","args":{"TargetFile":"/r/package.json","CodeContent":"{\"dependencies\":{\"a\":\"~1.2.3\"}}"}}}'
check "agy write passes a pin" 0 "" \
  '{"toolCall":{"name":"write_to_file","args":{"TargetFile":"/r/package.json","CodeContent":"{\"a\":\"1.2.3\"}"}}}'
check "agy edit removing a caret passes" 0 "" \
  '{"toolCall":{"name":"replace_file_content","args":{"TargetFile":"/r/package.json","ReplacementChunks":[{"TargetContent":"\"a\": \"^1.2.3\"","ReplacementContent":"\"a\": \"1.2.3\""}]}}}'
check "agy edit adding a range denies" 0 "$deny" \
  '{"toolCall":{"name":"replace_file_content","args":{"TargetFile":"/r/package.json","ReplacementChunks":[{"TargetContent":"\"a\": \"1.2.3\"","ReplacementContent":"\"a\": \">=1.2.3\""}]}}}'
check "agy prose arguments do not count" 0 "" \
  '{"toolCall":{"name":"replace_file_content","args":{"TargetFile":"/r/package.json","Description":"bump to >= 2","Instruction":"use ^2 later","TargetContent":"\"a\": \"1.0.0\"","ReplacementContent":"\"a\": \"2.0.0\""}}}'
check "agy single replace adding a caret denies" 0 "$deny" \
  '{"toolCall":{"name":"replace_file_content","args":{"TargetFile":"/r/package.json","Description":"pin","TargetContent":"\"a\": \"1.0.0\"","ReplacementContent":"\"a\": \"^2.0.0\""}}}'
check "agy 1.5 write denies a caret" 0 "$deny" \
  '{"toolCall":{"name":"write_file","args":{"Path":"/r/package.json","Content":"{\"dependencies\":{\"a\":\"^1.2.3\"}}"}}}'
check "agy 1.5 write passes a pin" 0 "" \
  '{"toolCall":{"name":"write_file","args":{"Path":"/r/package.json","Content":"{\"a\":\"1.2.3\"}"}}}'
check "agy 1.5 edit removing a caret passes" 0 "" \
  '{"toolCall":{"name":"edit_file","args":{"Path":"/r/package.json","Target":"\"a\": \"^1.2.3\"","Replacement":"\"a\": \"1.2.3\""}}}'
check "agy 1.5 edit adding a range denies" 0 "$deny" \
  '{"toolCall":{"name":"edit_file","args":{"Path":"/r/package.json","Target":"\"a\": \"1.2.3\"","Replacement":"\"a\": \">=1.2.3\""}}}'
check "agy read is ignored" 0 "" \
  '{"toolCall":{"name":"view_file","args":{"AbsolutePath":"/r/package.json"}}}'

w() { printf '{"tool_input":{"file_path":"/r/%s","content":%s}}' "$1" "$(printf '%s' "$2" | jq -Rs .)"; }
e() { printf '{"tool_input":{"file_path":"/r/%s","new_string":%s}}' "$1" "$(printf '%s' "$2" | jq -Rs .)"; }

check "write: engines range passes" 0 "" \
  "$(w package.json '{"name":"a","engines":{"node":">=20"},"dependencies":{"b":"1.2.3"}}')"
check "write: a peer range passes" 0 "" "$(w package.json '{"peerDependencies":{"react":">=18"}}')"
check "write: a script with >2 passes" 0 "" "$(w package.json '{"scripts":{"a":"echo x >2"}}')"
check "write: an x-range blocks" 2 "" "$(w package.json '{"dependencies":{"a":"1.x"}}')"
check "write: a tag blocks" 2 "" "$(w package.json '{"devDependencies":{"a":"next"}}')"
check "write: an alias to a range blocks" 2 "" "$(w package.json '{"dependencies":{"a":"npm:b@^1.0.0"}}')"
check "write: an alias to a version passes" 0 "" "$(w package.json '{"dependencies":{"a":"npm:@s/b@1.0.0"}}')"
check "write: other sources pass" 0 "" \
  "$(w package.json '{"dependencies":{"a":"workspace:*","b":"github:o/r","c":"file:../c"}}')"
check "write: a file that does not parse meets the expression" 2 "" \
  "$(w package.json '{"dependencies":{"a":"^1.2.3"},}')"
check "write: a bare requirement blocks" 2 "" "$(w requirements.txt 'requests')"
check "write: an upper bound blocks" 2 "" "$(w requirements.txt 'requests<3')"
check "write: a wildcard pin blocks" 2 "" "$(w requirements.txt 'requests==2.*')"
check "write: pins, a marker, a comment, an option and a reference pass" 0 "" \
  "$(w requirements.txt '# x
-r base.txt
requests==2.34.2 ; python_version < "3.13"
httpx[http2]==0.28.1  # y
pkg @ https://example.com/p.whl')"
check "write: hashes and continuations of a pin pass" 0 "" \
  "$(w requirements.txt 'requests==2.34.2 \
    --hash=sha256:aaaa \
    --hash=sha256:bbbb
httpx==0.28.1 --hash=sha256:cccc')"
check "write: a continued unpinned line blocks" 2 "" "$(w requirements.txt 'requests \
    --hash=sha256:aaaa')"
check "edit: a version alone passes" 0 "" "$(e requirements.txt '2.34.2')"
check "edit: an upper bound blocks" 2 "" "$(e requirements.txt 'requests<3')"
check "write: requires-python passes" 0 "" "$(w pyproject.toml 'requires-python = ">=3.11"')"
check "edit: requires-python passes" 0 "" "$(e pyproject.toml 'requires-python = ">=3.11"')"
check "write: a ranged dependency still blocks" 2 "" "$(w pyproject.toml 'dependencies = ["httpx>=0.27"]')"
check "agy write: engines pass" 0 "" \
  '{"toolCall":{"name":"write_file","args":{"Path":"/r/package.json","Content":"{\"engines\":{\"node\":\">=20\"}}"}}}'
check "agy write: a bare requirement is denied" 0 "$deny" \
  '{"toolCall":{"name":"write_file","args":{"Path":"/r/requirements.txt","Content":"requests"}}}'

printf '%s passed, %s failed\n' "$pass" "$fail"
[ "$fail" = 0 ]
