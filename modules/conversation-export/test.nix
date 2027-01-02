{ pkgs }:

pkgs.runCommand "conversation-export" { nativeBuildInputs = [ pkgs.python3 ]; } ''
  set -euo pipefail
  python3 -I ${./.}/test_redact.py
  touch $out
''
