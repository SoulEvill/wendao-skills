#!/usr/bin/env bash
# Run the installed launcher in a disposable profile shaped like deploy/t3.
set -euo pipefail
tool="$(cd "$(dirname "$0")/../.." && pwd -P)/skills/wd-meta-skill-loop/scripts/msl"
root="$(mktemp -d "${TMPDIR:-/tmp}/msl kit.XXXXXX")"
trap 'chmod -R u+w "$root"; rm -rf "$root"' EXIT
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
export HOME="$root/.local/home" MSL_BASH="$BASH"
unset MSL_HOME
mkdir -p "$HOME/bin"
cd "$HOME"
printf '#!/bin/sh\ntouch "$HOME/fetched"\nexit 1\n' > bin/npx
chmod +x bin/npx
export PATH="$HOME/bin:$PATH"

hub="$HOME/.wendao-skills"
one=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
two=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
legacy=cccccccccccccccccccccccccccccccccccccccc
name=wd-context
loop=wd-meta-skill-loop
# Leave an editable registration behind to exercise a later kit takeover.
mkdir -p ".agents/skills/$name" ".cursor/skills"
printf -- '---\nname: %s\n---\n' "$name" > ".agents/skills/$name/SKILL.md"
cp -R ".agents/skills/$name" .cursor/skills/
MSL_HOME="$root/stale" "$BASH" "$tool" add "$name" --kind skills-cli
mv ".agents/skills/$name" "$root/old"
mv ".cursor/skills/$name" "$root/copy"

for pin in "$one" "$two"; do
  mkdir -p "$hub/$pin/$name" "$hub/$pin/$loop/scripts"
  for s in "$name" "$loop"; do
    printf -- '---\nname: %s\n---\n%s\n' "$s" "$pin" > "$hub/$pin/$s/SKILL.md"
  done
  sed "s/^MSL_VERSION=.*/MSL_VERSION=$pin/" "$tool" > "$hub/$pin/$loop/scripts/msl"
  chmod -R a-w "$hub/$pin"
done
# A legacy launcher target must never run, even for a version probe.
mkdir -p "$hub/$legacy/$loop/scripts"
printf '#!/bin/sh\ntouch "$HOME/legacy-ran"\n' > "$hub/$legacy/$loop/scripts/msl"
ln -s "$one" "$hub/active"
for client in .agents .cursor .claude; do
  mkdir -p "$client/skills"
  for s in "$name" "$loop"; do
    ln -s "../../.wendao-skills/active/$s" "$client/skills/$s"
  done
done
installed="$HOME/.agents/skills/$loop/scripts/msl"
msl() { "$BASH" "${MSL_HOME:-$HOME/.meta-skill-loop}/bin/msl" "$@"; }
"$BASH" "$installed" init >/dev/null
mkdir .agents/skills/editable
echo original > .agents/skills/editable/SKILL.md
msl add editable
echo changed >> .agents/skills/editable/SKILL.md
msl keep editable -m change
msl add "$name"
state="$HOME/.meta-skill-loop/skills/$name"
test ! -e "$state/git"
test ! -e "$state/skill.yaml"
grep -Fx "path: ~/.wendao-skills/active/$name" "$state/feedback-only.yaml"
refuse() {
  if "$@" <<<evidence > "$root/output" 2>&1; then
    echo "unexpected success: $*" >&2
    exit 1
  fi
  grep -Eq 'feedback-only|installer|active installed path|MSL_HOME|profile HOME|installed.*init' "$root/output" || {
    cat "$root/output" >&2
    exit 1
  }
}
intact() {
  test ! -e "$HOME/fetched"
  test "$(readlink "$hub/active")" = "$1"
  for client in .agents .cursor .claude; do
    for s in "$name" "$loop"; do
      test "$(readlink "$client/skills/$s")" = "../../.wendao-skills/active/$s"
    done
  done
  for pin in "$one" "$two"; do diff -r "$root/before/$pin" "$hub/$pin"; done
}
capture() {
  local id record
  id="$(msl feedback add "$1" -t observation --session none <<<evidence | awk 'NR == 1 {print $1}')"
  record="$state/feedback/$id.md"
  grep -Fx "version: $2" "$record"
  grep -Fx "source_path: ~/.wendao-skills/$2/$name" "$record"
  grep -Ex 'content_sha256: [0-9a-f]{64}' "$record"
  grep -Fx "status: open" "$record"
}
cp -R "$hub" "$root/before"
# A signed-in agent can use a different HOME. Scope the override to msl.
(
  profile="$HOME"
  export HOME="$root/login"
  mkdir "$HOME"
  refuse "$BASH" "$installed" init
  ln -s "$installed" "$root/alias"
  refuse "$BASH" "$root/alias" init
  refuse "$BASH" "$hub/$one/$loop/scripts/msl" add "$name"
  refuse "$profile/.meta-skill-loop/bin/msl" feedback add "$name" -t wrong
  test -z "$(ls -A "$HOME")"
  HOME="$profile" bash "$profile/.agents/skills/$loop/scripts/msl" init
  HOME="$profile" "$profile/.meta-skill-loop/bin/msl" status "$name" | grep -F "$one"
  test "$HOME" = "$root/login"
  test ! -e "$HOME/.meta-skill-loop"
)
capture "$name" "$one"
cp "$state"/feedback/*.md "$root/first"
refuse msl add ".claude/skills/$loop" --kind local
msl add ".claude/skills/$loop"
test ! -e "$HOME/.meta-skill-loop/skills/$loop/git"
msl feedback add "$loop" -t self <<<evidence
intact "$one"
# No legacy discovery, fallback or launcher rewrite during a rollback.
test "$(msl version)" = "$one"
cp .meta-skill-loop/bin/msl "$root/launcher"
# Check the capability guard independently of the active pointer comparison.
mv "$hub/$one" "$hub/supported"
mv "$hub/$legacy" "$hub/$one"
refuse msl version
mv "$hub/$one" "$hub/$legacy"
mv "$hub/supported" "$hub/$one"
ln -sfn "$legacy" "$hub/active"
refuse msl feedback add "$name" -t legacy
test ! -e "$HOME/legacy-ran"
cmp "$root/launcher" .meta-skill-loop/bin/msl
records=("$state"/feedback/*.md)
test "${#records[@]}" = 1
ln -sfn "$two" "$hub/active"
refuse msl status "$name"
refuse "$BASH" "$installed" feedback add "$name" -t before-init
"$BASH" "$installed" init
test "$(msl version)" = "$two"
msl feedback add "$loop" -t upgraded <<<evidence | grep -F "$two"
msl status "$name" | grep -F "feedback-only" | grep -F "$two"
test "$(msl path "$name")" = "$hub/active/$name"
capture ".cursor/skills/$name" "$two"
refuse msl feedback add "$hub/$one/$name" -t retired
refuse msl feedback add "$name" -t override --version v1
refuse msl link "$name"
refuse msl keep "$name" -m change
refuse msl discard "$name"
refuse msl restore "$name"
refuse msl revert "$name" v1
refuse msl rollback "$name" v1 --yes
refuse msl git "$name" reset --hard
refuse msl update "$name"
for mode in --check --no-fetch --apply --abort --take-upstream; do
  refuse msl update "$name" "$mode"
done
intact "$two"
ln -sfn "$one" "$hub/active"
refuse msl feedback add "$name" -t before-init
"$BASH" "$installed" init
test "$(msl version)" = "$one"
capture "$name" "$one"
refuse msl feedback add "$hub/$two/$name" -t retired
test "$(msl feedback list "$name" | grep -c '^status: open$')" = 3
cmp "$root/first" "$state"/feedback/*-001.md
intact "$one"

# Same bytes, wrong link. Even a link pinned to today's release breaks launch.
ln -sfn "../../.wendao-skills/$one/$name" ".cursor/skills/$name"
refuse msl feedback add "$name" -t drift
refuse msl link "$name"
test "$(readlink ".cursor/skills/$name")" = "../../.wendao-skills/$one/$name"
ln -sfn "../../.wendao-skills/active/$name" ".cursor/skills/$name"
ln -sfn "./$one" "$hub/active"
refuse msl feedback add "$name" -t invalid
test "$(readlink "$hub/active")" = "./$one"
ln -sfn "$one" "$hub/active"
test "$(msl feedback list "$name" | grep -c '^status: open$')" = 3
chmod u+w "$hub/$one/$name/SKILL.md"
echo drift >> "$hub/$one/$name/SKILL.md"
refuse msl status "$name"
refuse msl status
test "$(grep -c "^$name .*error" "$root/output")" = 1
grep "^$loop .*read-only" "$root/output"
grep '^editable .*clean' "$root/output"
refuse msl feedback add "$name" -t drift
grep -Fx drift "$hub/$one/$name/SKILL.md"
cp "$root/before/$one/$name/SKILL.md" "$hub/$one/$name/"
chmod a-w "$hub/$one/$name/SKILL.md"
id="$(awk '/^id: / { print $2 }' "$root/first")"
refuse msl feedback mark "$id" applied --fixed-in v1
msl feedback mark "$id" applied
grep -Fx 'status: applied' "$state/feedback/$id.md"
test "$(msl feedback list "$name" | grep -c '^status: open$')" = 2
MSL_HOME="$hub/active/$name/private" refuse "$BASH" "$installed" init
intact "$one"

# Recreate stale copy metadata in a different profile without a same-name
# kit install. Make the stage writable so permissions cannot mask a move.
(
  export HOME="$root/other"
  mkdir -p "$HOME/.agents/skills" "$HOME/.cursor/skills"
  cp -R "$root/old" "$HOME/.agents/skills/$name"
  cp -R "$root/copy" "$HOME/.cursor/skills/$name"
  "$BASH" "$tool" add "$name"
  meta="$HOME/.meta-skill-loop/skills/$name/skill.yaml"
  cp "$meta" "$root/original"
  chmod u+w "$hub/$two"
  refuse msl link "$hub/$two/$name"
  printf '  - %s\n' "$hub/$two/$name" >> "$meta"
  refuse msl link "$name"
  test ! -L "$HOME/.cursor/skills/$name"
  cp "$root/original" "$meta"
  mkdir "$HOME/.meta-skill-loop/archive"
  ln -s "$hub/$two" "$HOME/.meta-skill-loop/archive/copies"
  refuse msl link "$name"
  test ! -L "$HOME/.cursor/skills/$name"
  rm "$HOME/.meta-skill-loop/archive/copies"
  msl link "$name"
  test -L "$HOME/.cursor/skills/$name"
  chmod a-w "$hub/$two"
)
intact "$one"

# An older msl could bind Git to a physical release and save the client
# symlinks as candidate copies. Do not treat them as editable after a switch.
msl remove "$name"
refuse msl add "$hub/$two/$name"
export MSL_HOME="$root/stale"
"$BASH" "$installed" init
state="$MSL_HOME/skills/$name"
refuse msl update "$name" --check
refuse msl update "$name"
refuse msl link "$name"
refuse msl feedback add "$name" -t stale
sed "s|^path: .*|path: ~/.wendao-skills/$two/$name|" "$state/skill.yaml" > "$root/meta"
mv "$root/meta" "$state/skill.yaml"
git --git-dir="$state/git" config core.worktree "$hub/$two/$name"
refuse msl link "$name"
refuse msl discard "$name"
refuse msl restore "$name"
intact "$one"
