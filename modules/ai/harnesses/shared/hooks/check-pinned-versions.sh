#!/usr/bin/env bash
# Block floating/unpinned versions in dependency manifests.
# Exit 2 blocks the action in Claude Code and Cursor; Antigravity CLI blocks
# on a {"decision":"deny"} reply instead. Its write tools put the new text in
# Content or Replacement, and before 1.5 in CodeContent or ReplacementContent;
# the other string arguments are the old text or the model's own prose, which
# must not count.
# Accepts Claude, Cursor and Antigravity CLI input shapes.
# A fragment does not show which section it sits in, so a range inside
# engines or peerDependencies is still refused in an edit; the whole file passes.
set -euo pipefail

INPUT=""
if [ ! -t 0 ]; then INPUT=$(cat); fi
[ -z "$INPUT" ] && exit 0

FILE=$(printf '%s' "$INPUT" | jq -r '(.tool_input.file_path // .file_path // .tool_input.path // .toolCall.args.Path // .toolCall.args.TargetFile // empty)' 2>/dev/null || true)

case "${FILE##*/}" in
  package.json|requirements*.txt|pyproject.toml|Cargo.toml|Gemfile) ;;
  *) exit 0 ;;
esac

CONTENT=$(printf '%s' "$INPUT" | jq -r '
  if .toolCall then
    [.toolCall.args | .. | objects | (.Content, .Replacement, .CodeContent, .ReplacementContent) | strings] | join("\n")
  else (.tool_input.content // .tool_input.new_string // .content // .new_string // empty) end' 2>/dev/null || true)
[ -z "$CONTENT" ] && exit 0

BASE=${FILE##*/}
WHOLE=0
if printf '%s' "$INPUT" | jq -e 'if .toolCall then ((.toolCall.args // {}) | (.Content? // .CodeContent?) | strings | true) else ((.tool_input.content // .content) | strings | true) end' >/dev/null 2>&1; then WHOLE=1; fi

FLOATING='["'\''][[:space:]]*[~^][0-9]|["'\''][[:space:]]*(latest|\*)["'\'']|[>~]=[[:space:]]*[0-9]|(^|[^=])>[[:space:]]*[0-9]'
BLOCK=0

# A whole requirements file is judged one logical line at a time.
unpinned_requirement() {
  local line acc="" pin direct
  pin='^[A-Za-z0-9][A-Za-z0-9._-]*[[:space:]]*(\[[^]]*\])?[[:space:]]*\(?===?[[:space:]]*[A-Za-z0-9._+!-]+\)?$'
  direct='^[A-Za-z0-9][A-Za-z0-9._-]*[[:space:]]*(\[[^]]*\])?[[:space:]]*@[[:space:]]'
  while IFS= read -r line || [ -n "$line" ]; do
    if [[ $line == *\\ ]]; then acc="$acc${line%\\} "; continue; fi
    line="$acc$line"; acc=""
    line="${line#"${line%%[![:space:]]*}"}"
    [[ $line == '#'* ]] && continue
    line="${line%%[[:space:]]#*}"
    line="${line%%[[:space:]]--*}"
    line="${line%"${line##*[![:space:]]}"}"
    [ -z "$line" ] && continue
    [[ $line == -* || $line == ./* || $line == ../* || $line == /* || $line == '~'* || $line == *://* || $line == *.whl || $line == *.tar.gz || $line == *.zip ]] && continue
    [[ $line =~ $direct ]] && continue
    line="${line%%;*}"
    line="${line%"${line##*[![:space:]]}"}"
    [[ $line =~ $pin ]] && continue
    return 0
  done <<<"$1"
  return 1
}

case "$BASE" in
  package.json)
    if [ "$WHOLE" = 1 ] && printf '%s' "$CONTENT" | jq -e 'type == "object"' >/dev/null 2>&1; then
      exact='[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?'
      BAD=$(printf '%s' "$CONTENT" | jq -r --arg exact "$exact" '
        [(.dependencies, .devDependencies, .optionalDependencies) | objects | to_entries[] | .value | strings
         | select((test("^" + $exact + "$")
             or test("^npm:(@[^/@]+/)?[^/@]+@" + $exact + "$")
             or test("^(file|link|workspace|catalog|git|http|https|github|gitlab|bitbucket)[:+]")
             or test("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(#.*)?$")) | not)] | length' 2>/dev/null || echo 0)
      [ "${BAD:-0}" != 0 ] && BLOCK=1
    elif echo "$CONTENT" | grep -qE "$FLOATING"; then BLOCK=1; fi ;;
  requirements*.txt)
    if [ "$WHOLE" = 1 ]; then
      if unpinned_requirement "$(printf '%s' "$CONTENT" | tr -d '\r')"; then BLOCK=1; fi
    elif echo "$CONTENT" | grep -qE "$FLOATING|[<!]=?[[:space:]]*[0-9]"; then BLOCK=1; fi ;;
  pyproject.toml)
    if printf '%s\n' "$CONTENT" | grep -vE '^[[:space:]]*requires-python[[:space:]]*=' | grep -qE "$FLOATING"; then BLOCK=1; fi ;;
  *)
    if echo "$CONTENT" | grep -qE "$FLOATING"; then BLOCK=1; fi ;;
esac

if [ "$BLOCK" = 1 ]; then
  REASON="Floating version detected. Pin exact versions only (no ^, ~, >=, >, latest, or *)."
  if printf '%s' "$INPUT" | jq -e '.toolCall' >/dev/null 2>&1; then
    jq -cn --arg reason "$REASON" '{decision: "deny", reason: $reason}'
    exit 0
  fi
  echo "$REASON" >&2
  exit 2
fi
