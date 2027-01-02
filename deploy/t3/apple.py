"""Opt-in Apple silicon bootstrap. Imported only from the verified stage."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
T3 = "0.1.18"
CHECKSUM = "87f84d2fcce6ddc3bada3373bb32fac216892310a6b7e8891f6f2cbe4090f26d"
CODEX = "0.180.0"
CLAUDE = "2.1.358"
NATIVE = Path("node_modules/@anthropic-ai/claude-code-darwin-arm64/claude")
REQUIREMENT = ('identifier "com.anthropic.claude-code" and anchor apple generic '
               'and certificate leaf[subject.OU] = "Q6L2SF6YDW"')
SYSTEM = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"


def real(path):
    if path.is_symlink() or path.resolve() != path:
        raise ValueError(f"Refusing linked path: {path}")
    return path


def executable(path, root):
    target = path.resolve(strict=True)
    if not (target.is_relative_to(root) and target.is_file() and os.access(target, os.X_OK)):
        raise ValueError(f"Expected an executable inside {root}")
    return target


def version(binary, expected, env):
    found = subprocess.check_output([binary, "--version"], env=env, cwd=env["HOME"],
                                    text=True, timeout=25).strip()
    if found != expected:
        raise ValueError(f"Expected {expected}")


def defaults(home):
    path = real(home / "userdata/settings.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("Unsafe settings file")
    settings = json.loads(path.read_bytes()) if path.exists() else {}
    if not isinstance(settings, dict):
        raise ValueError("Invalid T3 settings")
    if "defaultRuntimeMode" not in settings:
        settings["defaultRuntimeMode"] = "approval-required"
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / "settings.json"
            staged.write_text(json.dumps(settings, indent=2) + "\n")
            os.replace(staged, path)


def npm(name, dest, env):
    if not real(dest).exists():
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            build = Path(tmp) / "build"
            build.mkdir()
            for file in ("package.json", "package-lock.json"):
                shutil.copyfile(HERE / (name + "-cli") / file, build / file)
            subprocess.run(["npm", "ci", "--ignore-scripts", "--include=optional", "--no-audit",
                            "--no-fund", "--fetch-retries=1", "--cache", str(Path(tmp) / "cache")],
                           env=env, cwd=build, check=True, timeout=240)
            check_package(name, build, env)
            build.rename(dest)
    check_package(name, dest, env)


def check_package(name, folder, env):
    if name == "codex":
        binary = folder / "node_modules/.bin/codex"
        executable(binary, folder)
        version(binary, "codex-cli " + CODEX, env)
    else:
        binary = folder / NATIVE
        executable(binary, folder)
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "-R=" + REQUIREMENT, binary],
                       env=env, check=True, timeout=30)
        version(binary, CLAUDE + " (Claude Code)", env)


def t3(dest, env):
    if not real(dest).exists():
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            archive = Path(tmp) / "dist.tar.gz"
            url = f"https://github.com/pingdotgg/t3code/releases/download/v{T3}/t3-{T3}-darwin-arm64.tar.gz"
            subprocess.run(["/usr/bin/curl", "-q", "--fail", "--location", "--proto", "=https",
                            "--max-time", "240", "--output", archive, url], env=env, check=True)
            with archive.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != CHECKSUM:
                    raise ValueError("Wrong T3 release checksum")
            build = Path(tmp) / "bundle"
            build.mkdir()
            subprocess.run(["/usr/bin/tar", "-xzf", archive, "-C", build, "--strip-components", "1"],
                           check=True, env=env, timeout=120)
            executable(build / "t3", build)
            version(build / "t3", "t3 v" + T3, env)
            build.rename(dest)
    executable(dest / "t3", dest)
    version(dest / "t3", "t3 v" + T3, env)


def replace_link(path, target):
    if path.is_symlink() and os.readlink(path) == str(target):
        return
    if path.exists() and not path.is_symlink():
        raise ValueError(f"Unmanaged command: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        link = Path(tmp) / path.name
        link.symlink_to(target)
        os.replace(link, path)


def install(host, claude):
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("Provisioning requires Apple silicon macOS")
    runtime = real(host.runtime)
    dest = runtime / ("t3-" + T3)
    if host.config["cli"] != str(dest / "t3") or "path" in host.config:
        raise ValueError("Use the pinned T3 location and isolated default PATH")
    tools = real(runtime / "bin")
    pin = real(runtime / "claude-local") / "claude"
    target = runtime / ("claude-" + CLAUDE)
    pinned = executable(pin, runtime) if os.path.lexists(pin) else None
    if claude and pinned and (not pin.is_symlink() or pinned != target / NATIVE):
        raise ValueError("Conflicting local Claude pin")
    commands = {k: shutil.which(k, path=SYSTEM) for k in ("git", "python3", "node")}
    if not all(commands.values()):
        raise ValueError("Provide Git, Python and Node before provisioning")
    if cursor := shutil.which("cursor-agent", path=SYSTEM):
        commands["cursor-agent"] = cursor
        agent = shutil.which("agent", path=SYSTEM)
        if agent and os.path.samefile(agent, cursor):
            commands["agent"] = agent
    selected = target / NATIVE if claude else pinned or shutil.which("claude", path=SYSTEM)
    if selected:
        commands["claude"] = selected
    for name in commands:
        path = tools / name
        if path.exists() and not path.is_symlink():
            raise ValueError(f"Unmanaged command: {path}")
    runtime.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runtime) as tmp:
        env = host.environment()
        env.pop("CODEX_HOME", None)
        env.update(HOME=tmp, T3CODE_HOME=str(Path(tmp) / "host"), PATH=SYSTEM)
        npm("codex", runtime / "codex", env)
        if claude or pinned == target / NATIVE:
            npm("claude", target, env)
        t3(dest, env)
    defaults(host.host)
    if claude:
        replace_link(pin, Path("..") / target.name / NATIVE)
    for name, command in commands.items():
        replace_link(tools / name, command)
