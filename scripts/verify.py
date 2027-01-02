"""Run the catalog's local checks with disposable homes. No live agent calls."""
import argparse
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def check(name, command, evidence, env):
    result = subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            encoding="utf-8", errors="replace", timeout=300)
    proof = re.search(evidence, result.stdout, re.MULTILINE)
    if result.returncode or not proof:
        print(result.stdout, file=sys.stderr)
        raise SystemExit(f"{name} failed or did not produce evidence")
    print(f"{name}: {proof.group(1)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portable", action="store_true",
                        help="Only validate packaging, CLI startup, offline routes and contract parity")
    parser.add_argument("--t3", type=Path, help="Run native probes with an approved absolute T3 CLI path")
    args = parser.parse_args()
    if args.t3 and (args.portable or not args.t3.is_absolute() or
                    not args.t3.is_file() or not os.access(args.t3, os.X_OK)):
        parser.error("--t3 requires a full run and an absolute executable path")
    if os.name != "posix" and not args.portable:
        parser.error("Full checks need POSIX and Bash. Use --portable for the native smoke tests.")
    print(platform.system(), platform.machine(), platform.python_version(),
          "portable" if args.portable else "full", flush=True)
    python = [sys.executable, "-B", "-X", "utf8"]
    with tempfile.TemporaryDirectory(prefix="wd checks ") as home:
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT",
                                         "LANG", "LC_ALL", "TEST_BASH") if k in os.environ}
        env.update(HOME=home, USERPROFILE=home, TMP=home, TEMP=home, TMPDIR=home,
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
                   GIT_TERMINAL_PROMPT="0", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        check("catalog", python + ["scripts/validate_package.py"], r"^(Validated [1-9]\d* .+)$", env)
        suites = [("package", "test*.py"), ("pr_review", "test*.py"), ("deploy", "test*.py")]
        if args.portable:
            suites = [("package", "test_validate_package.py"), ("package", "test_portable.py")]
            # Use the same drift check as the full workspace suite.
            subprocess.run(python + ["scripts/build_workspace_contract.py", "--check"],
                           cwd=ROOT, env=env, timeout=30, check=True)
        for suite, pattern in suites:
            check(pattern if args.portable else suite,
                  python + ["-m", "unittest", "discover", "-s", f"tests/{suite}", "-p", pattern, "-v"],
                  r"^(Ran [1-9]\d* tests? in .+)\n\s*OK$", env)
        if not args.portable:
            # The native exercises start temporary local servers. Never infer consent
            # from a provider environment or discover a binary on PATH.
            native = dict(env)
            if args.t3:
                native["PORTFOLIO_TEST_T3"] = str(args.t3)
            else:
                print("No --t3 supplied. Skipping two native server tests.", flush=True)
            expected = r"^(Ran [1-9]\d* tests? in .+\n\s*OK" + ("" if args.t3 else r" \(skipped=2\)") + r")$"
            check("portfolio", python + ["-m", "unittest", "discover", "-s", "tests/portfolio", "-v"],
                  expected, native)
            check("simulator review", python + ["-IS", "tests/t3_pilot.py"],
                  r"^(Simulator review verified both documents and refused shared terms alone)$", env)
            if sys.platform.startswith("linux"):
                info = subprocess.run(["mkdir", "--version"], env=env, capture_output=True,
                                      text=True, timeout=5)
                print("Lock test environment:", info.stdout.partition("\n")[0] or "unknown mkdir", flush=True)
            check("feedback", ["bash", "tests/meta_loop/run.sh"], r"^([1-9]\d* passed, 0 failed)$", env)


if __name__ == "__main__":
    main()
