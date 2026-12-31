#!/usr/bin/env bash
# Recreate a waiter that resumes after the previous holder has been replaced.
set -euo pipefail
tool="$(cd "$(dirname "$0")/../.." && pwd)/skills/wd-meta-skill-loop/scripts/msl"
if [ "${1:-}" = worker ]; then
  # Use a fresh shell per contender so $$ is the actual owner PID.
  source "$tool" version >/dev/null
  lock_workspace
  if ! (set -C; : > "$MSL_HOME/inside") 2>/dev/null; then
    echo "overlapping critical sections" >&2
    exit 1
  fi
  sleep 0.04
  test -f "$MSL_HOME/lock/owner.$$"
  rm "$MSL_HOME/inside"
  echo "$$" >> "$MSL_HOME/completed"
  exit 0
fi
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

# Model two mkdir callers both reporting success for the same directory.
# An existing holder must still prevent entry, independent of feedback IDs.
: > "$MSL_HOME/lock/held"
(
  mkdir() {
    if [ "$1" = "$MSL_HOME/lock" ]; then return 0; fi
    command mkdir "$@"
  }
  sleep() { : > "$MSL_HOME/waited"; exit 0; }
  source "$tool" version >/dev/null
  lock_workspace
  echo "entered while another writer held the lock" >&2
  exit 1
)
test -f "$MSL_HOME/waited"
test -f "$MSL_HOME/lock/held"
rm "$MSL_HOME/lock/owner.$$" "$MSL_HOME/lock/held"
rmdir "$MSL_HOME/lock"

for round in 1 2 3; do
  : > "$MSL_HOME/completed"
  workers=()
  for i in 1 2 3 4 5 6 7 8; do
    "$BASH" "$0" worker &
    workers+=("$!")
  done
  failed=0
  for pid in "${workers[@]}"; do wait "$pid" || failed=1; done
  test "$failed" = 0
  test "$(wc -l < "$MSL_HOME/completed")" -eq 8
  test ! -e "$MSL_HOME/lock"
done
