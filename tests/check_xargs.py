"""Probe release commands and xargs output failures with synthetic data only."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from test_mktemp import ARCH, RELEASE, microsoft, require
from test_text_pipeline import pe


def run(cmd, data=b"", stdout=subprocess.PIPE):
    return subprocess.run(cmd, input=data, stdout=stdout, stderr=subprocess.PIPE, timeout=15)


def inventory(exe, root):
    result = run([exe, "--list"])
    require(result.returncode == 0 and not result.stderr, "Cannot list utilities")
    names = result.stdout.decode("ascii").splitlines()
    # Use the manager's utility_names filter. Hash sorted names without a trailing LF.
    names = sorted(n for n in names if n not in ("[", "coreutils-manager"))
    require("paste" in names and "la" not in names, "Unexpected command set")
    digest = hashlib.sha256("\n".join(names).encode()).hexdigest()
    print(f"Release inventory: {len(names)} utilities, SHA256 {digest}")
    left, right = root / "left", root / "right"
    left.write_bytes(b"a\nb\n")
    right.write_bytes(b"1\n2\n")
    paste = run([exe, "paste", left, right])
    require(paste.returncode == 0 and paste.stdout == b"a\t1\nb\t2\n", "paste merge")
    require(run([exe, "paste", "--help"]).returncode == 0, "paste help")
    require(run([exe, "la", root]).returncode != 0, "Unexpected la dispatch")
    require(run([exe, "ls", "--color=auto", "-AFhl", root]).returncode == 0, "ls options")
    print("paste and ls passed, no standalone la")


def check(cmd, phase):
    for name, args in [("help", ["--help"]), ("version", ["--version"]), ("echo", [])]:
        data = b"" if args else b"one two\n"
        good = run([*cmd, *args], data)
        require(good.returncode == 0 and good.stdout and not good.stderr, "Normal output")
        if not args:
            require(good.stdout == data, "Echo output")
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as dst:
            result = run([*cmd, *args], data, dst)
        panic = b"panicked" in result.stderr
        print(f"{phase} {name}: status={result.returncode} panic={panic}")
        if phase == "before":
            require(panic and result.returncode != 0, "Upstream behavior changed")
        if phase == "after":
            require(not panic and result.returncode == 1 and b"Error: " in result.stderr,
                    "Expected an ordinary output error")


if __name__ == "__main__":
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch, machine, digest = ARCH[os.environ["RUNNER_ARCH"]]
    phase = sys.argv[1]
    require(phase in ("release", "before", "after"), "Unknown phase")
    if phase == "release":
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = microsoft(root, arch, digest)
            pe(exe, machine)
            print(f"Microsoft {RELEASE} {arch} verified by SHA256 and PE type")
            inventory(exe, root)
            check([exe, "xargs"], phase)
    elif len(sys.argv) == 3:
        exe = Path(sys.argv[2]).resolve(strict=True)
        pe(exe, machine)
        check([exe, "xargs"], phase)
    else:
        exe = Path("source/target/debug/xargs.exe").resolve()
        pe(exe, machine)
        check([exe], phase)
