#!/usr/bin/env -S PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin python3 -ISB
"""Stage, bind and verify an approved T3 host release. No network except explicit Apple setup."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if sys.version_info < (3, 11):
    sys.exit("Python 3.11+ required. Run the shortcut with an approved absolute Python path and -ISB.")
sys.dont_write_bytecode = True

SKILLS = {"wd-context", "wd-workspace", "wd-meta-skill-loop", "wd-pr-review", "wd-portfolio"}
CLIENTS = (".agents", ".claude", ".cursor")
SHORTCUTS = ("t3", "status", "brief", "Open.command")
ENTRY = Path("deploy/t3/host.py")
SHA = r"[0-9a-f]{40}"
SYSTEM = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
LOCAL_GIT = dict(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                 GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
QUIET = dict(T3CODE_TELEMETRY_ENABLED="false", T3CODE_TELEMETRY_TIER="off",
             DO_NOT_TRACK="1", DISABLE_TELEMETRY="1", DISABLE_ERROR_REPORTING="1",
             CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", OTEL_SDK_DISABLED="true",
             DD_TRACE_ENABLED="false", DD_INSTRUMENTATION_TELEMETRY_ENABLED="false")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def native_command(root, args):
    """Distinguish CLI subcommands from server startup, paths and host preflight."""
    if not args or args[0] in ("serve", "preflight"):
        return False
    return args[0] in ("--help", "--version", "-h", "-V") or (
        bool(re.fullmatch("[a-z][a-z0-9-]*", args[0])) and not os.path.lexists(root / args[0]))


def canonical(path):
    require(path.is_absolute() and path.resolve() == path and not path.is_symlink(),
            f"Redirected or relative path: {path}")
    return path


def outside_checkout(path, root):
    require(path.is_absolute(), "Use absolute host paths")
    resolved = path.resolve()
    # Check both the command's location and its target. A linked worktree
    # has a .git file, so testing only for directories misses it.
    candidates = {path, resolved}
    if path.is_symlink():
        candidates.add(Path(os.path.normpath(path.parent / path.readlink())))
    for candidate in candidates:
        for parent in (candidate, *candidate.parents):
            if parent == root and candidate.is_relative_to(root / ".runtime"):
                continue
            if not os.path.lexists(parent / ".git"):
                continue
            # Homebrew itself uses Git. Accept only the system command of
            # the same name, never an arbitrary file in the prefix.
            if (parent == Path("/opt/homebrew") and path.is_symlink()
                    and resolved == (parent / "bin" / path.name).resolve()):
                continue
            raise ValueError(f"Keep host configuration and tools outside product checkouts: {path}")


def directory(path):
    if canonical(path).exists():
        info = path.stat()
        require(path.is_dir() and info.st_uid == os.geteuid() and not info.st_mode & 0o022,
                f"Use a trusted host directory: {path}")
    return path


def owned(path, *, private=False):
    info = canonical(path).stat()
    require(path.is_file() and info.st_nlink == 1 and info.st_uid == os.geteuid()
            and not info.st_mode & (0o077 if private else 0o022), f"Unsafe local file: {path}")
    return path.read_bytes()


def create_private(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent) as out:
        out.write(data)
        out.flush()
        os.link(out.name, path)


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "Duplicate configuration key")
    return dict(pairs)


def child(root, name):
    require(isinstance(name, str) and name not in ("", ".", "..") and Path(name).name == name,
            "Expected a single local name")
    return canonical(root / name)


def git(repo, *args, data=None):
    env = dict(LOCAL_GIT, PATH=SYSTEM)
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
         "-C", repo, *args], env=env, input=data, timeout=30, stderr=subprocess.PIPE)


def primary(repo):
    require(canonical(repo / ".git").is_dir(), f"Missing primary Git checkout: {repo}")
    paths = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel")
    require(paths.decode().splitlines() == [str(repo / ".git"), str(repo)], "Wrong checkout binding")


def host_root(root):
    directory(root)
    outside_checkout(root.parent, root)
    if os.path.lexists(root / ".git"):
        directory(root / ".git")
        primary(root)
        require(not git(root, "ls-files", "-z", "--", "t3-host.json", ".local/home",
                        ".local/host", ".runtime"), "Keep private host state out of the Git index")
    return root


def release(repo, pin):
    """Read raw Git objects only. Ignore staging, worktree edits, attributes and replacement refs."""
    require(re.fullmatch(SHA, pin) and git(repo, "cat-file", "-t", pin) == b"commit\n",
            "Expected a full reviewed commit")
    files = {}
    for entry in git(repo, "ls-tree", "-rz", pin, "--", "skills", "deploy/t3").split(b"\0"):
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        name = Path(raw.decode())
        require(mode in ("100644", "100755") and kind == "blob" and ".." not in name.parts
                and str(name).encode() == raw, "Unsafe release entry")
        if name.parts[0] == "skills":
            name = name.relative_to("skills")
            require(name.parts[0] in SKILLS, "Unexpected catalog entry")
        else:
            require(name.is_relative_to("deploy/t3"), "Unexpected kit entry")
        files[name] = (oid, 0o500 if mode == "100755" else 0o400)
    require(ENTRY in files and files[ENTRY][1] == 0o500 and
            all(Path(n, "SKILL.md") in files for n in SKILLS), "Incomplete host release")
    return files


def verify(dest, files):
    require(canonical(dest).is_dir(), "Missing staged release")
    expected = set(files) | {p for name in files for p in name.parents if p != Path(".")}
    require({p.relative_to(dest) for p in dest.rglob("*")} == expected, "Release contents differ")
    for name in expected | {Path(".")}:
        path = canonical(dest / name)
        if name not in files:
            require(path.is_dir() and path.stat().st_mode & 0o7777 == 0o500,
                    f"Missing or writable release directory: {name}")
            continue
        oid, mode = files[name]
        data = owned(path, private=True)
        digest = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        require(digest == oid and path.stat().st_mode & 0o7777 == mode, f"Release mismatch: {name}")


def stage(repo, dest, files):
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        request = "".join(oid + "\n" for oid, _ in files.values()).encode()
        blobs = io.BytesIO(git(repo, "cat-file", "--batch", data=request))
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            candidate = Path(tmp)
            for name, (oid, mode) in files.items():
                found, kind, size = blobs.readline().split()
                require(found.decode() == oid and kind == b"blob", "Missing Git blob")
                path = candidate / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as out:
                    out.write(blobs.read(int(size)))
                require(blobs.read(1) == b"\n", "Truncated Git blob")
                path.chmod(mode)
            for folder in candidate.rglob("*"):
                if folder.is_dir():
                    folder.chmod(0o500)
            candidate.chmod(0o500)
            verify(candidate, files)
            candidate.rename(dest)
    verify(dest, files)


class Host:
    def __init__(self, root, pin):
        self.root = host_root(root)
        self.config = cfg = json.loads(owned(root / "t3-host.json", private=True), object_pairs_hook=unique)
        local = directory(root / ".local")
        self.home = directory(local / "home")
        self.host = directory(local / "host")
        self.runtime = directory(root / ".runtime")
        self.hub = directory(self.home / ".wendao-skills")
        self.active = self.hub / "active"
        self.app = child(root, cfg["coordinator"])
        self.catalog = child(root, cfg["toolkit"])
        require(self.app != self.catalog and {self.app.name, self.catalog.name} <= cfg["workspaces"].keys(),
                "Register both coordinator and toolkit")
        for spec in cfg["workspaces"].values():
            digest = spec["sha256"]
            require(re.fullmatch(r"[a-f0-9]{64}", digest) and int(digest, 16),
                    "Set the approved workspace SHA-256")
        require(type(cfg["port"]) is int and 1 <= cfg["port"] <= 65535, "Invalid port")
        cli = Path(cfg["cli"])
        outside_checkout(cli, root)
        require(not cli.resolve().is_relative_to(self.hub) and cli not in [root / s for s in SHORTCUTS],
                "Select the native CLI, not a host shortcut")
        if "codex_home" in cfg:
            require(canonical(Path(cfg["codex_home"])).is_dir(), "Use an existing Codex home or omit codex_home")
        if "path" in cfg:
            require(isinstance(cfg["path"], list) and cfg["path"], "Set approved PATH directories")
        self.paths = cfg.get("path", [str(self.runtime / "codex/node_modules/.bin"),
                                      str(self.runtime / "bin"), "/usr/bin", "/bin"])
        for value in self.paths:
            require(":" not in value, "Invalid PATH entry")
            path = Path(value)
            outside_checkout(path, root)
            if path.is_relative_to(self.runtime):
                directory(path)
            if path.is_dir() and value not in SYSTEM.split(":"):
                for command in path.iterdir():
                    if command.is_symlink():
                        outside_checkout(command, root)
        primary(self.catalog)
        self.files = release(self.catalog, pin)
        self.dest = directory(self.hub / pin)
        self.layout = directory(self.home / ".config") / "wd-roadmap.json"
        self.portfolio = self.home / ".config/wd-portfolio.json"

    def environment(self):
        keep = set("http_proxy https_proxy no_proxy all_proxy node_use_env_proxy codex_network_proxy_active "
                   "ws_proxy wss_proxy ssl_cert_file ssl_cert_dir tmpdir user lang lc_all term "
                   "__cf_user_text_encoding".split())
        env = {k: v for k, v in os.environ.items() if k.lower() in keep}
        env.update(QUIET, HOME=str(self.home), T3CODE_HOME=str(self.host), PATH=os.pathsep.join(self.paths))
        if "codex_home" in self.config:
            env["CODEX_HOME"] = self.config["codex_home"]
        return env

    def init_map_pins(self):
        require(os.name == "posix" and not self.root.stat().st_mode & 0o077,
                "Use an owner-only POSIX host root for map pins")
        pins = {self.root / f"workspace.{name}.json.sha256": spec["sha256"].encode("ascii")
                for name, spec in self.config["workspaces"].items()}
        if (self.root / ".git").exists():
            # Include staged deletions while permitting an unborn operator repository.
            tree = ["--with-tree=HEAD"] if git(self.root, "rev-parse", "--revs-only", "HEAD").strip() else []
            names = [path.name for path in pins]
            require(not git(self.root, "ls-files", "-z", *tree, "--",
                            *(":(literal,icase)" + name for name in names)),
                    "Keep map pins out of the host index and HEAD")
            paths = b"".join(os.fsencode(name) + b"\0" for name in names)
            try:
                ignored = git(self.root, "check-ignore", "-z", "--stdin", data=paths)
            except subprocess.CalledProcessError as exc:
                raise ValueError("Check Git exclusions for all map pins") from exc
            require(ignored == paths, "Ignore all map pins in the host repository")
        missing = {}
        for path, digest in pins.items():
            try:
                info = path.lstat()
            except FileNotFoundError:
                missing[path] = digest + b"\n"
                continue
            require(info.st_mode & 0o7777 in (0o400, 0o600) and info.st_size in (64, 65)
                    and owned(path, private=True) in (digest, digest + b"\n"), f"Review existing map pin: {path}")
        for path, data in missing.items():
            create_private(path, data)

    def checked_links(self, action, *, refresh_from=None, init_map_pins=False):
        bind = action == "bind"
        pin = owned(self.root / "toolkit.commit").decode().strip()
        # A new pin is a request for the next bind. CLI calls still use the
        # active release, verified independently against its own Git objects.
        require(pin == self.dest.name or (action == "passthrough" and re.fullmatch(SHA, pin)),
                "Review the host commit pin")
        layout_source = self.root / "roadmap-layout.json"
        if action in ("bind", "check", "setup"):
            layout = owned(layout_source)
            version = json.loads(layout, object_pairs_hook=unique)["version"]
            require(type(version) is int and version == 1, "Invalid layout")
            if refresh_from is not None:
                previous = owned(self.layout, private=True)
                require(hashlib.sha256(previous).hexdigest() == refresh_from,
                        "Installed layout differs from the reviewed SHA-256")
            elif canonical(self.layout).exists() or not bind:
                require(owned(self.layout, private=True) == layout,
                        "Private layout differs. Review both copies before bind --refresh-layout-from")
        links = {self.home / c / "skills" / s: self.active / s for c in CLIENTS for s in sorted(SKILLS)}
        links.update({self.root / s: self.active / ENTRY for s in SHORTCUTS})
        missing = {}
        for path, source in links.items():
            directory(path.parent)
            target = os.path.relpath(source, path.parent)
            if bind and not os.path.lexists(path):
                missing[path] = target
            else:
                require(path.is_symlink() and os.readlink(path) == target, f"Unmanaged or missing link: {path}")
        if os.path.lexists(self.active) or not bind:
            require(self.active.is_symlink() and re.fullmatch(SHA, os.readlink(self.active))
                    and canonical(self.hub / os.readlink(self.active)).is_dir(), "Unmanaged release pointer")
        if not bind:
            require(self.active.resolve(strict=True) == self.dest, "Wrong active release")
            return
        self.preflight()
        if init_map_pins:
            self.init_map_pins()
        for path, target in missing.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(target)
        if refresh_from is not None:
            with tempfile.TemporaryDirectory(dir=self.layout.parent) as tmp:
                staged = Path(tmp) / self.layout.name
                staged.write_bytes(layout)
                require(owned(self.layout, private=True) == previous and owned(layout_source) == layout,
                        "Layout changed during preflight")
                os.replace(staged, self.layout)
        elif not self.layout.exists():
            self.layout.parent.mkdir(parents=True, exist_ok=True)
            create_private(self.layout, layout)
        with tempfile.TemporaryDirectory(dir=self.hub) as tmp:
            link = Path(tmp) / "active"
            link.symlink_to(self.dest.name)
            os.replace(link, self.active)
        self.checked_links("check")

    def check_runtime(self):
        path = directory(self.host / "userdata") / "settings.json"
        require(path.is_file(), "Supply approved T3 userdata/settings.json before startup")
        settings = json.loads(owned(path), object_pairs_hook=unique)
        expected = self.config.get("expected_runtime_mode", "approval-required")
        require(expected in ("approval-required", "full-access") and isinstance(settings, dict)
                and settings.get("defaultRuntimeMode") == expected,
                "Review defaultRuntimeMode in T3 settings and the expected host runtime mode")

    def check_portfolio_binding(self):
        cfg = json.loads(owned(self.portfolio, private=True), object_pairs_hook=unique)
        require(cfg["home"] == str(self.host) and cfg["projects"][cfg["coordinator"]] == str(self.app)
                and cfg["cli"] in (self.config["cli"], str(self.root / "t3")), "Wrong portfolio binding")

    def check_startup(self):
        self.checked_links("check")
        self.check_runtime()
        env = self.environment()
        cli = canonical(Path(self.config["cli"]))
        require(cli.is_file() and os.access(cli, os.X_OK), f"Missing or non-executable T3 CLI: {cli}")
        version = self.config.get("expected_t3_version", "0.1.18")
        require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), "Set an exact expected_t3_version")
        expected = "t3 v" + version
        banner = subprocess.check_output([cli, "--version"], cwd=self.root, env=env,
                                         text=True, timeout=25, stdin=subprocess.DEVNULL)
        require(banner.removesuffix("\n") == expected, f"Expected {expected} from {cli}")
        self.preflight()
        workflow = self.host / "workflows/wd-portfolio.ts"
        if os.path.lexists(self.portfolio) or os.path.lexists(workflow):
            self.check_portfolio_binding()
            # Installer --check also succeeds before the first install.
            require(canonical(workflow).is_file(), "Missing installed portfolio workflow")
            subprocess.run([sys.executable, "-ISB", self.dest / "wd-portfolio/install.py",
                            "--check", self.portfolio], cwd=self.root, env=dict(env, **LOCAL_GIT),
                           check=True, timeout=30, stdin=subprocess.DEVNULL)
        print(f"Startup checks passed for {expected}. Server not checked.")

    def preflight(self, current=None):
        for name, spec in self.config["workspaces"].items():
            repo = child(self.root, name)
            primary(repo)
            if current is not None:
                if repo != self.app:
                    continue
                common = git(current, "rev-parse", "--path-format=absolute", "--git-common-dir")
                require(Path(common.decode().strip()).resolve() == repo / ".git", "Wrong coordinator worktree")
                repo = current
            cases = child(self.root, spec["cases"])
            owned(cases)
            env = dict(HOME=str(self.home), PATH=SYSTEM, CONTEXT_EXPECT_MAP=spec["sha256"])
            for command in ([self.dest / "wd-workspace/scripts/workspace.py", "check",
                             "--project", spec["project"], "--cases", cases],
                            [self.dest / "wd-context/scripts/brief.py", "--preview"]):
                subprocess.run([sys.executable, "-ISB", *command, "--repo", repo], cwd=self.root,
                               stdout=subprocess.DEVNULL, env=env, check=True, timeout=30)

    def launch(self, name, args):
        if name in ("t3", "Open.command"):
            require(os.environ.get("CONTEXT_WORKSPACE", "") in ("", str(self.root / "workspace.json")),
                    "Unexpected workspace override")
            if args[:1] == ["check-startup"]:
                require(len(args) == 1, "Use check-startup alone")
                self.check_startup()
                return
        passthrough = name == "t3" and native_command(self.root, args)
        self.checked_links("passthrough" if passthrough else "launch")
        env = self.environment()
        cwd = self.root
        if name == "brief":
            cwd = Path.cwd()
            self.preflight(cwd)
            require(not any(a.startswith("--w") for a in args), "Use the registered workspace")
            env["CONTEXT_EXPECT_MAP"] = self.config["workspaces"][self.app.name]["sha256"]
            command = [sys.executable, "-ISB", self.dest / "wd-context/scripts/brief.py",
                       *args, "--repo", cwd]
        elif name == "status":
            require(Path.cwd() in (self.root, self.app),
                    "Run status from the host root or primary coordinator checkout")
            owned(self.layout, private=True)
            cwd = self.app
            primary(cwd)
            self.check_portfolio_binding()
            if "T3CODE_THREAD_ID" in os.environ:
                env["T3CODE_THREAD_ID"] = os.environ["T3CODE_THREAD_ID"]
            command = [sys.executable, "-ISB", self.dest / "wd-portfolio/wd.py",
                       *(args or ["status"]), "--profile", self.portfolio]
        else:
            if args and args[0] == "preflight":
                require(len(args) == 1, "Use preflight alone")
                self.preflight()
                print("Workspace checks passed")
                return
            if passthrough:
                canonical(self.host / "userdata/settings.json")
            else:
                self.check_runtime()
            if not args or args[0] == "--headless":
                require(len(args) <= 1, "Use --headless alone")
                self.preflight()
                cwd = self.app
                args = ["--host", "127.0.0.1", "--port", str(self.config["port"]),
                        "--auto-bootstrap-project-from-cwd", *(["--no-browser"] if args else []), cwd]
            command = [self.config["cli"], *args]
        os.chdir(cwd)
        os.execve(command[0], command, env)


def main():
    os.umask(0o077)
    entry = Path(sys.argv[0])
    if entry.name in SHORTCUTS:
        script = entry.resolve(strict=True)
        dest = script.parents[2]
        host = Host(dest.parents[3], dest.name)
        verify(host.dest, host.files)
        host.launch(entry.name, sys.argv[1:])
        return
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=["stage", "bind", "check", "setup"])
    parser.add_argument("--root", required=True, type=Path, help="Trusted absolute host directory")
    parser.add_argument("--commit", required=True, help="Independently approved full commit")
    binding = parser.add_mutually_exclusive_group()
    binding.add_argument("--refresh-layout-from", metavar="SHA256",
                         help="On bind only, replace the installed layout matching this reviewed digest")
    binding.add_argument("--init-map-pins", action="store_true",
                         help="On bind only, create missing private pins from approved workspace digests")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--offline", action="store_true", help="Check only (default)")
    modes.add_argument("--apple-silicon", action="store_true", help="Provision pinned T3 and Codex")
    parser.add_argument("--claude", action="store_true", help="Also provision signed Claude Code")
    args = parser.parse_args()
    if args.refresh_layout_from is not None and args.action != "bind":
        parser.error("--refresh-layout-from requires bind")
    if args.init_map_pins and args.action != "bind":
        parser.error("--init-map-pins requires bind")
    if (args.claude and not args.apple_silicon) or (args.action != "setup" and
                                                   (args.apple_silicon or args.offline)):
        parser.error("Provision only with setup --apple-silicon [--claude]")
    host = Host(args.root, args.commit)
    if args.action == "stage":
        stage(host.catalog, host.dest, host.files)
    else:
        verify(host.dest, host.files)
        host.checked_links(args.action, refresh_from=args.refresh_layout_from, init_map_pins=args.init_map_pins)
        if args.action in ("check", "setup"):
            host.preflight()
            if args.apple_silicon:
                sys.path.insert(0, str(host.dest / ENTRY.parent))
                import apple
                apple.install(host, args.claude)
    print(f"Verified {args.action} {host.dest.name} ({len(host.files)} files)")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        sys.exit(f"T3 host check failed: {exc}")
