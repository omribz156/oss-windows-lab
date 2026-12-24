"""Compare pipe, redirect and file inputs with synthetic bytes on native Windows."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def verify_machine(binary, target):
    expected, runner = {
        "aarch64-pc-windows-msvc": (0xAA64, "ARM64"),
        "x86_64-pc-windows-msvc": (0x8664, "X64"),
    }[target]
    require(os.environ.get("RUNNER_ARCH") == runner, "Wrong runner architecture")
    with binary.open("rb") as exe:
        exe.seek(60)
        exe.seek(int.from_bytes(exe.read(4), "little"))
        require(exe.read(4) == b"PE\0\0", "Expected a PE binary")
        require(int.from_bytes(exe.read(2), "little") == expected, "Wrong binary architecture")


def check(before, after, target):
    for binary in (before, after):
        verify_machine(binary, target)
    with TemporaryDirectory() as directory:
        def run(exe, *args, data=None, stdin=None):
            return subprocess.run([exe, "-C", *args], input=data, stdin=stdin, cwd=directory,
                                  capture_output=True, timeout=15)

        original = run(before, data=b"abc")
        require(original.returncode != 0 and b"/dev/stdin" in original.stderr,
                "Baseline no longer reproduces")
        print("Confirmed the original pipe failure")
        fixture = Path(directory) / "stdin"
        fixture.write_bytes(bytes(range(256)) * 300)
        payload = fixture.read_bytes()
        for skip, limit in ((0, 16), (1, 17), (255, 4), (65537, 511), (76799, 1)):
            args = ("-s", str(skip), "-n", str(limit))
            named = run(before, *args, fixture.name, data=b"ignored")
            require(named.returncode == 0 and named.stdout and not named.stderr,
                    "Named file baseline failed")
            with fixture.open("rb") as source:
                for result in (run(after, *args, data=payload),
                               run(after, *args, stdin=source),
                               run(after, *args, fixture.name, data=b"ignored")):
                    require(result.returncode == 0 and result.stdout == named.stdout
                            and not result.stderr, f"Mismatch at offset {skip}")
        empty = run(after, data=b"")
        require(empty.returncode == 0 and not empty.stdout and not empty.stderr,
                "Empty pipe failed")
        print("Native PE, five offsets, three input paths and empty pipe passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3])
