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

check "write: spaces and parentheses around a pin pass" 0 "" "$(w requirements.txt 'foo ( == 1.2.3 )
bar	==	2.0')"
check "write: a trailing comma after a pin passes" 0 "" "$(w requirements.txt 'foo==1.0,')"
check "write: a version split inside its digits passes" 0 "" "$(w requirements.txt 'foo==1.\
2.3')"
check "write: a name split inside its letters passes" 0 "" "$(w requirements.txt 'fo\
o==1.2.3')"
check "write: a comment line inside a continuation ends it" 0 "" "$(w requirements.txt 'foo==1.0 \
# note
bar==2.0')"
check "write: a bare requirement after a comment ending in a backslash blocks" 2 "" "$(w requirements.txt '# note \
requests')"
check "write: a trailing comment ending in a backslash joins the next line" 2 "" "$(w requirements.txt 'requests # note \
flask==1.0')"
check "write: a continuation open at the end of the file is judged" 2 "" "$(w requirements.txt 'requests \')"
check "write: a marker holding a URL does not hide a range" 2 "" \
  "$(w requirements.txt 'requests>=2.0; platform_release != "a://b"')"
check "write: a requirements-dev file is judged too" 2 "" "$(w requirements-dev.txt 'requests')"
check "edit: a not-equal bound blocks" 2 "" "$(e requirements.txt 'requests!=2.0')"

check "write: an optional dependency range blocks" 2 "" "$(w package.json '{"optionalDependencies":{"a":"^1.0.0"}}')"
check "write: a bare owner/repo and a git+ url pass" 0 "" \
  "$(w package.json '{"dependencies":{"a":"o/r#abc123","b":"git+https://h/o/r.git#v1.2.3","c":"link:../c","d":"catalog:"}}')"
check "write: overrides are judged like dependencies" 2 "" "$(w package.json '{"overrides":{"a":"^1.0.0"}}')"
check "write: a nested override range blocks" 2 "" "$(w package.json '{"overrides":{"a":{"b":">=1.0.0"}}}')"
check "write: nested overrides, a reference and a pin pass" 0 "" \
  "$(w package.json '{"overrides":{"a":{".":"1.0.0","b":"2.0.0"},"c":"$c"}}')"
check "write: resolutions are judged like dependencies" 2 "" "$(w package.json '{"resolutions":{"**/a":"~1.2.3"}}')"
check "write: pnpm overrides are judged like dependencies" 2 "" "$(w package.json '{"pnpm":{"overrides":{"a":">=1"}}}')"
check "write: pnpm settings that are not overrides pass" 0 "" "$(w package.json '{"pnpm":{"onlyBuiltDependencies":["a"]}}')"
check "write: a range hidden in a github ref blocks" 2 "" "$(w package.json '{"dependencies":{"a":"github:u/r#semver:>=1.0.0"}}')"
check "write: a range hidden in an owner/repo ref blocks" 2 "" "$(w package.json '{"dependencies":{"a":"u/r#semver:^1"}}')"
check "write: a range hidden in a git+ ref blocks" 2 "" "$(w package.json '{"dependencies":{"a":"git+https://h/o/r.git#semver:1.x"}}')"
check "write: a semver range after another component blocks" 2 "" \
  "$(w package.json '{"dependencies":{"a":"github:u/r#path:pkg::semver:^1"}}')"
check "write: a percent-encoded semver range blocks" 2 "" \
  "$(w package.json '{"dependencies":{"a":"github:u/r#semver%3A%5E1"}}')"
check "write: a percent-encoded letter in a range blocks" 2 "" \
  "$(w package.json '{"overrides":{"a":"github:u/r#%73emver:>=1"}}')"
check "write: a path component in a github ref passes" 0 "" \
  "$(w package.json '{"dependencies":{"a":"github:u/r#v1.2.3::path:pkg"}}')"
check "write: a tag in a github ref passes" 0 "" "$(w package.json '{"dependencies":{"a":"github:u/r#v1.2.3"}}')"
check "write: Cargo.toml still blocks a range" 2 "" "$(w Cargo.toml 'serde = "~1.2"')"
check "write: Cargo.toml passes a version" 0 "" "$(w Cargo.toml 'serde = "1.0.1"')"
check "write: Gemfile still blocks a range" 2 "" "$(w Gemfile "gem 'rails', '> 7.0'")"
check "write: Gemfile passes a version" 0 "" "$(w Gemfile "gem 'rails', '7.0.1'")"

printf '%s passed, %s failed\n' "$pass" "$fail"
[ "$fail" = 0 ]
