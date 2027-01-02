# Optional T3 host kit

Use this kit for a private, pinned deployment of the [five skills](../../README.md#skills)
and their local launch commands. For ordinary installation use the [skills CLI](../../README.md#install).
The kit needs POSIX, Python 3.11+, Git, symlinks and an `env` supporting `-S`.
Staging, binding and checking run offline without a provider, login, server or npm.
Launching T3 requires a separately approved executable. Workflows, services,
credentials and server data stay under local administration.

## What this folder deploys

`host.py` stages the release and runs the shortcuts. Only the optional
Apple installer uses `apple.py` and the two npm lockfiles. The JSON template
is an example. The operator supplies the private host profile, approved
commit and map digests, checkouts, maps, cases, layout and runtime settings.
Keep the optional portfolio profile and rendered workflow on that host.

| Phase | Effect |
| --- | --- |
| `stage` | Copy the five skills and this kit from the pinned Git objects into a read-only release. |
| `bind` | Check routing, create missing links and layout, then switch the active release. |
| `check` or `setup --offline` | Compare the bound release, links and layout and run map checks. No runtime required. |
| `./t3 preflight` | Verify the active pin, links, map digests, routes and reader previews without T3 or workflows. |
| `./t3 check-startup` | Check the configured runtime and optional portfolio without launching. |
| `./t3` | Check settings and routes, then start T3 on loopback from the coordinator checkout. |

The host owns all 15 client links. Treat them and the staged files as
immutable. Do not run `msl link` or another installer against these paths.
Ship edits through a new reviewed pin and bind.

A managed Linux container can instead mount the selected reviewed skill
folders read-only, supply its own tools, identities, mounts and writable
state, and run [offline evaluations](../../tests/README.md) in a disposable
worker. Follow the [portable rollout](../../docs/rollout.md) for map checks.
This path needs none of the personal kit's fixed layout, symlinks or launchers.

## Prepare a host

Use one canonical, operator-owned directory outside product checkouts.
It may itself be the primary checkout of a dedicated private host configuration
repository. Protect it, its ancestors, Git metadata, executable search paths
and releases from untrusted writers. Use a trusted shell with a clean PATH.
Set `PYTHON` to an approved absolute Python 3.11+ executable, for example
`PYTHON=/usr/local/bin/python3`. Verify with `"$PYTHON" -ISB -V`.
The kit cannot sandbox its own user or protect a launcher that has already
been replaced. Do maintenance exclusively.

For a Git-managed host keep its existing `.git` directory. Exclude
`/t3-host.json`, `/.local/`, `/.runtime/`, `/.bootstrap.*/`, private layouts,
credential directories and shortcut links from version control, for example
through the host's local `.git/info/exclude`. Exclusions do not untrack files.
The kit refuses indexed host profiles, runtime files and state under
`.local/home` or `.local/host`. It does not edit the host repository's index.
Host-local binaries and command links belong under `$ROOT/.runtime`.
Product checkouts, including linked worktrees under `.local/host`, cannot
supply executables. Keep the host root separate from any enclosing checkout.

* Set `ROOT` to the absolute host directory, for example `/srv/example`. Use
  `umask 077`. Register the existing primary Git checkouts as siblings, for
  example `app`, `catalog` and `knowledge`. Keep local knowledge in a separate
  repository. The kit never initializes, fetches or checks out history.
* Prepare [workspace maps and routing cases](../../skills/wd-workspace/README.md)
  under `ROOT` for the coordinator and catalog. Use `workspace.app.json` and
  `workspace.catalog.json` or the reader's default `workspace.json` for one.
  Use each map's full independently approved SHA-256. Placeholders fail
  validation. Binding and checks compare pins with the discovered maps. Keep checkouts,
  map files and case files at real paths.
* Copy the reviewed [template](t3-host.example.json) to `$ROOT/t3-host.json`
  (0600). Substitute local names, project IDs, port and absolute paths.
  Omit `codex_home` if unused. The launcher drops inherited `CODEX_HOME`.
  To retain an existing Codex profile, set `codex_home` to its approved,
  canonical absolute directory, independent of the calling HOME. The kit
  never creates this directory or copies credentials.
* Preserve `$ROOT/.local/home` as HOME and `$ROOT/.local/host` as T3CODE_HOME.
  Keep the private v1 layout at `$ROOT/roadmap-layout.json` (minimal example
  `{"version":1}`). Binding creates a missing `.local/home/.config/wd-roadmap.json`
  and refuses a different copy unless [explicitly refreshed](#refresh-the-private-layout).
  For status, retain the [portfolio profile](../../skills/wd-portfolio/README.md#deployment)
  at `.local/home/.config/wd-portfolio.json` (0600), bound to that T3 home,
  coordinator checkout and CLI. No workflow definition is installed or changed.

### Choose the runtime before staging

* **Preprovisioned POSIX host.** Set `cli` in `t3-host.json` to the approved
  native T3 executable. Set `path` to approved directories for Git, Python and
  any available providers. For the existing private runtime omit `path` to
  retain its isolated search order described below. Offline checks verify
  deployment and routing without running T3 or provisioning tools.
* **Opt-in Apple silicon bootstrap.** Use the pinned native path and omit
  `path` as described in [Apple setup](#optional-apple-silicon-setup).
  Stage and check offline first. Provisioning is a separate explicit command.

The **portfolio** profile's `cli` can remain the absolute path to
`$ROOT/t3` or point directly to the same native executable. The **host**
profile must point to the native executable so the shortcut cannot call itself.
Expand all paths before writing JSON. Neither profile expands shell variables.

### Check runtime settings before startup

On a preprovisioned host the owner supplies
`$ROOT/.local/host/userdata/settings.json`. For a new private home the minimal
settings are `{"defaultRuntimeMode":"approval-required"}`. Use a regular
owner-controlled file and preserve all existing preferences. Server startup
checks this mode without changing it. Missing, redirected or mismatched
settings stop startup. Offline verification can run before settings exist.

Apple setup adds `approval-required` only if the mode is absent. If the owner
has separately approved an existing `full-access` choice, the private host
profile must explicitly match it with `expected_runtime_mode`. The kit
never switches a host to full access. Check the actual thread mode separately.

## Stage, check and switch

Get the full reviewed Git commit and SHA-256 of its `deploy/t3/host.py`
independently from the release owner. Use a complete trusted local Git object
store. From outside the catalog checkout, with `ROOT`, `PIN` and `HOST_SHA256` set,
extract just the bootstrap file into a new private directory. The sample
assumes the catalog is named `catalog`. Stop on any failure.

```sh
set -eu
umask 077
cd "$ROOT"
BOOT=$(mktemp -d "$ROOT/.bootstrap.XXXXXXXX")
env -i PATH="$PATH" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  GIT_ALLOW_PROTOCOL= GIT_NO_LAZY_FETCH=1 git --no-replace-objects \
  -c core.fsmonitor=false -c core.hooksPath=/dev/null -C "$ROOT/catalog" \
  cat-file blob "$PIN:deploy/t3/host.py" > "$BOOT/host.py"
"$PYTHON" -ISB - "$BOOT/host.py" "$HOST_SHA256" <<'PY'
import hashlib, pathlib, sys
if hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest() != sys.argv[2]:
    sys.exit("Unapproved bootstrap")
PY
"$PYTHON" -ISB "$BOOT/host.py" stage --root "$ROOT" --commit "$PIN"
```

Staging reads committed blobs only. It makes the release read-only, compares
names, file modes and bytes, and refuses a damaged existing release. The active
release and client links stay unchanged.

For initial cutover, pause use of the shortcuts. Back up the pin, layout,
profiles, current active target and exact client link targets. Record which
shortcuts exist. Move regular launchers such as `t3`, `status`, `Open.command`
and their installers together to private storage outside the host path,
preserving modes. Leave no alias or fallback. Bind refuses to overwrite
regular files. Preserve managed client links, private state, runtime and
checkouts. Set the regular owner-controlled `$ROOT/toolkit.commit` file to
the approved full SHA on one line.

```sh
"$PYTHON" -ISB "$BOOT/host.py" bind --root "$ROOT" --commit "$PIN"
"$PYTHON" -ISB "$BOOT/host.py" check --root "$ROOT" --commit "$PIN"
"$PYTHON" -ISB "$BOOT/host.py" setup --offline --root "$ROOT" --commit "$PIN"
"$PYTHON" -ISB "$ROOT/t3" preflight
```

Bind verifies both maps, cases and reader previews before switching
`.local/home/.wendao-skills/active` to the staged commit with one rename.
It creates missing relative links under `.agents/skills`, `.claude/skills`
and `.cursor/skills` in the private HOME. The four root symlinks `t3`, `status`,
`brief` and `Open.command` all target `active/deploy/t3/host.py` through
the same pointer. Their invocation names select the operation.
It refuses unmanaged files, redirected directories and conflicting targets.
Initial creation of missing links and layout is separate from that rename.
After interruption inspect the pin and rerun bind. Both check and offline
setup compare all 15 links, shortcuts, the active release and private layout,
then run workspace preflight without writing. Retire the temporary bootstrap
after any approved setup. Later maintenance can use a freshly verified
bootstrap from the same commit.

### Optional pins for direct readers

For direct `wd-context` calls without the launcher, use a dedicated,
owner-only POSIX host root (0700). A private operator Git repository may
deliberately track the map JSON. Never track the pins. Exclude
`/workspace.*.json.sha256` in `.git/info/exclude` before provisioning.
Pins must be absent from both the index and HEAD.

For a release with managed reader support, add `--init-map-pins` to the
offline bind command above. After all workspace checks pass, bind creates
missing `$ROOT/workspace.<primaryName>.json.sha256` files using only the
approved lowercase digests in `t3-host.json`, even for a default map.
New pins are regular owner files (0600). Matching single-link owner files
at 0400 or 0600 stay untouched. Symlinks, linked operator worktrees and
host roots inside another checkout fail even before the first pin exists.
Bare bind and offline setup never create or rotate pins.

To rotate, pause readers, review the new map and digest independently,
move the previous pin to private backup and update the map and host profile.
Repeat the explicit bind and verify a direct reader preview before resuming.
On failure restore the approved set together.

### Before and after a restart

From the bound host root run `./t3 check-startup` alone. It repeats the
bound release and workspace checks and requires the configured canonical
executable to report exactly `t3 v0.1.18` via `--version`. For a separately
reviewed runtime set `expected_t3_version` in `t3-host.json` to its exact
numeric version. Verify provenance independently. The check uses the same
private HOME and T3CODE_HOME as launch and checks `defaultRuntimeMode`.

If either `$HOME/.config/wd-portfolio.json` or
`$T3CODE_HOME/workflows/wd-portfolio.ts` exists in those private homes,
both must exist. The check verifies the profile binding and runs the pinned
skill's `install.py --check` to compare the rendered definition.
It never installs, repairs, contacts a server or starts a workflow.
Stop on failure. Ordinary launch does not run this extra check.

| Change | Before restart | After an authorized restart |
| --- | --- | --- |
| Skills, maps or layout | Bind or refresh as needed and run `preflight`. New shortcut calls see the switch immediately. | Verify discovery and routing in a fresh client session. A server restart alone cannot refresh an existing thread. |
| CLI, homes or settings | Run `check-startup` against the intended host. | Confirm the running version, homes and a new thread's mode. |
| Workflow or rendering inputs | Follow the [drain and upgrade procedure](../../skills/wd-portfolio/README.md#change-a-workflow-and-roll-back). Run `check-startup` after installation while stopped. | Keep submissions frozen until fresh approved runs prove loaded versions and behavior and prior records are intact. |

### Upgrade and recover

* Pause [feedback](../../skills/wd-meta-skill-loop/README.md) before switching
  releases in either direction. After binding and checking a release with
  managed feedback support, run
  `HOME="$ROOT/.local/home" bash "$ROOT/.local/home/.agents/skills/wd-meta-skill-loop/scripts/msl" init`
  as the profile owner before resuming. Leave provider logins unchanged.
  If rolling back to a release without that support, keep feedback paused.
  Never initialize or run its older `msl` against the feedback workspace.
* Stage the new approved pair, update the pin, then bind and check again.
  Keep the symlinks in place. While a new full SHA awaits bind, direct CLI
  commands such as `./t3 thread list --json` continue through the verified
  active release. Startup, preflight, status and the reader require a matching
  pin. A malformed pin or damaged release stops even CLI passthrough.
* To roll back between kit releases repeat with the saved pair and previous
  stage. A pre-kit release lacks the host entry point. For a failed first
  cutover, pause use, identify and move aside only the newly created links,
  restore the recorded active target, client links, pin, layout, profiles and
  regular launchers from the trusted backup, then repeat the original offline
  checks. Stop on unknown changes. Keep current server records intact. Handle
  [workflow upgrades](../../skills/wd-portfolio/README.md#change-a-workflow-and-roll-back)
  separately.
* Keep releases read-only. Use `-ISB` for direct Python invocations and keep
  Finder metadata out of the release. Unexpected files including `.DS_Store`
  and `__pycache__` fail comparison. With a fresh verified bootstrap, isolate
  the damaged directory outside discovery during maintenance and restage the
  same approved commit. Never execute a suspect shortcut to repair itself.

For an independently authorized native diagnostic during recovery, use the
approved absolute binary `NATIVE` and trusted `APPROVED_PATH` from the host
inventory. Run outside checkouts. This explicit route bypasses kit checks.
Use only after confirming both homes and the executable independently.

```sh
env -i PATH="$APPROVED_PATH" HOME="$ROOT/.local/home" T3CODE_HOME="$ROOT/.local/host" \
  T3CODE_TELEMETRY_ENABLED=false T3CODE_TELEMETRY_TIER=off DO_NOT_TRACK=1 \
  OTEL_SDK_DISABLED=true "$NATIVE" --version
```

## Refresh the private layout

Keep the current pin. Back up and review the installed layout and the proposed
v1 `$ROOT/roadmap-layout.json` privately. Source edits leave normal launches
available. Status uses the installed copy until refresh. Check and ordinary
bind reject a mismatch. Review both copies again if either changed unexpectedly.

During exclusive maintenance compute the installed file's SHA-256, compare it
with the reviewed backup and set `OLD` to that approved digest. Use the
verified bootstrap for this pin.

```sh
"$PYTHON" -ISB -c 'import hashlib, pathlib, sys
print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' \
  "$ROOT/.local/home/.config/wd-roadmap.json"
```

```sh
"$PYTHON" -ISB "$BOOT/host.py" bind --root "$ROOT" --commit "$PIN" --refresh-layout-from "$OLD"
"$PYTHON" -ISB "$BOOT/host.py" check --root "$ROOT" --commit "$PIN"
```

Bind requires the matching existing private file and rechecks both copies
after preflight before atomic replacement. The layout and release pointer
are separate renames. Refresh separately from an upgrade. To reverse, put
the approved backup back at the source path and repeat with the digest of
the currently installed copy.

## Use the bound release

Finder can start with only `/usr/bin:/bin`. The shortcuts use `env -S` to find
the first `python3` in `/opt/homebrew/bin`, `/usr/local/bin`, `/usr/bin` and
`/bin` in that order. Python 3.9 stops with an error. Before using Finder or a
portfolio profile pointing to the shortcut, test
`env -i PATH=/usr/bin:/bin "$ROOT/t3" preflight`. If the first interpreter is
too old, run `"$PYTHON" -ISB "$ROOT/t3"` from a trusted terminal. Direct
invocation bypasses the shebang for that command only. Nested CLI calls via
the shortcut still need a working interpreter on its fixed path.

* `./t3` or `./Open.command` preflights and opens the coordinator on
  `127.0.0.1`. `./t3 --headless` adds `--no-browser`. Other arguments pass
  through unchanged from the host root, including any explicit network flags.
  Authorize those commands separately. Launch never provisions providers.
* Use `"$ROOT/status"` only from the host root or the primary coordinator
  checkout root. It defaults to portfolio status and forwards other actions
  to the coordinator adapter. It refuses every other starting directory.
* From a linked coordinator worktree run `"$ROOT/brief" --preview --json`
  using the absolute host-owned path. This checks the primary Git binding,
  worktree registration and map pin with either caller HOME. Use
  `"$ROOT/brief" --changed README.md --json` for an approved knowledge read.
  No launcher or configuration is loaded from the worktree.

For an approved view-only coordinator worktree listed in `readCheckouts`,
stay in that worktree and invoke the installed adapter directly. Absolute
paths work with either HOME and preserve the adapter's checkout checks.
Only `view` and `roadmap` are available there for reading the portfolio.

```sh
"$PYTHON" -ISB "$ROOT/.local/home/.agents/skills/wd-portfolio/wd.py" \
  --profile "$ROOT/.local/home/.config/wd-portfolio.json" view
```

## Optional Apple silicon setup

Only after network and local install approval, use a profile with no `path`
key and the absolute CLI `$ROOT/.runtime/t3-0.1.18/t3` (expand ROOT yourself).
This retains the private Codex bin directory, `.runtime/bin`, `/usr/bin` and
`/bin` in that order. Require trusted Git, Python, Node and npm in the standard
Homebrew or system locations. Use the same verified bootstrap and pin.

```sh
"$PYTHON" -ISB "$BOOT/host.py" setup --apple-silicon --root "$ROOT" --commit "$PIN"
```

Independently confirm the archive checksum and npm locks before approval.
This checks the T3 archive SHA-256, installs Codex 0.180.0 with locked npm
dependencies and lifecycle scripts disabled, checks versions in a temporary
home, and defaults new threads to approval-required only if unset. Existing
local Claude pins take precedence over system discovery. Add `--claude` to
provision Claude Code 2.1.358 with its lock, signing requirement and version
check. Resolve pin conflicts manually. Treat existing binaries and profile
directories as trusted inputs. Version checks alone do not establish provenance.
The setup does not sign in or start a service. Run the [offline tests](../../tests/README.md)
and verify real binaries and local permissions separately on each approved host.
