#!/usr/bin/env bash
# Recreate a waiter that resumes after the previous holder has been replaced.
set -euo pipefail
tool="$(cd "$(dirname "$0")/../.." && pwd)/skills/wd-meta-skill-loop/scripts/msl"
root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT
export HOME="$root" MSL_HOME="$root/state"
mkdir -p "$MSL_HOME/lock"
echo 999999 > "$MSL_HOME/lock/pid"
(
  kill() {
    if [ "$2" = 999999 ]; then
      rm "$MSL_HOME/lock/pid"
      : > "$MSL_HOME/lock/owner.$$"
      return 1
    fi
    builtin kill "$@"
  }
  sleep() { exit 0; }
  source "$tool" init >/dev/null
)
test -f "$MSL_HOME/lock/owner.$$" || { echo "lost successor lock" >&2; exit 1; }
