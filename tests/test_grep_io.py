"""Exercise CRLF and shared offsets on disposable Windows runners."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from test_mktemp import ARCH, microsoft, require
from test_text_pipeline import pe


def check(cmd, root, phase):
    def invoke(args, **kwargs):
        proc = subprocess.run([*cmd, *args], cwd=root, capture_output=True, timeout=15, **kwargs)
        require(proc.returncode in (0, 1) and not proc.stderr, "Unexpected grep error")
        return proc.returncode, proc.stdout

    tree = root / "tree"
    tree.mkdir()
    (tree / "a.txt").write_bytes(b"plain hit\n")
    (tree / " a.txt").write_bytes(b"spaced hit\n")
    excludes = root / "excludes"
    for pattern in (b" a.txt \t\n", b" a.txt\r\n", b" a.txt"):
        excludes.write_bytes(pattern)
        result = invoke(["-rh", "--exclude-from=excludes", "hit", "tree"])
        require(result == (0, b"plain hit\n" if phase == "after" else b"spaced hit\n"),
                "Check leading space in exclude list")
    excludes.write_bytes(b"a.txt  \r\n")
    require(invoke(["-rh", "--exclude-from=excludes", "hit", "tree"]) == (0, b"spaced hit\n"),
            "Check trailing space in exclude list")
    print(f"Verified {phase} exclusion patterns=4", flush=True)

    patterns = root / "patterns"
    patterns.write_bytes(b"red\r\nblue\r\n")
    data = b"red\r\nother\r\nblue\r\n"
    normal = invoke(["-Fxf", "patterns"], input=data)
    count = invoke(["-Fc", "red\r"], input=b"red\r\nred\rinside\n")
    require(invoke(["-UFxf", "patterns"], input=data) == (0, b"red\r\nblue\r\n"), "Binary mode")
    require(invoke(["-F", "red"], input=data) == (0, b"red\n"), "Normal literal")
    expect = (0, b"red\nblue\n")
    count_ok = count == (0, b"1\n")
    print(f"Verified {phase} binary and literal controls, text patterns={normal == expect}, "
          f"literal CR={count_ok}", flush=True)
    if phase == "after":
        require(normal == expect and count_ok, "CRLF handling")
        (root / "input").write_bytes(data)
        require(invoke(["-Fxf", "-", "input"], input=patterns.read_bytes()) == expect, "Stdin -f")
        require(invoke(["-Fxf", "patterns"], input=data.replace(b"\r", b"")) == expect, "LF input")
        patterns.write_bytes(b"red\r\n\r\nblue")
        require(invoke(["-Fxf", "patterns"], input=b"red\r\n\r\nblue") == (0, b"red\n\nblue\n"),
                "Empty and unterminated patterns")
    if phase == "before":
        require(normal == (1, b"") and count == (0, b"2\n"), "Check CRLF baseline")

    path = root / "stream"
    for args in (["-m1", "q"], ["-cm1", "q"], ["-m1", "^q"], ["-zm1", "q"]):
        path.write_bytes(b"a\nq")
        with path.open("rb", buffering=0) as src:
            src.seek(2)
            require(invoke(args, stdin=src)[0] == 0, "Expected match")
            offset = src.tell()
            with path.open("ab") as dst:
                dst.write(b"XYZ")
            rest = src.read()
            if phase == "after":
                require(offset == 3 and rest == b"XYZ", "Lost appended data")
            elif phase == "before":
                require(offset == 4 and rest == b"YZ", "Check unterminated baseline")
            print(f"Verified {phase} offset={offset} remaining={len(rest)}", flush=True)
    path.write_bytes(b"q\r\ncontext\r\n")
    with path.open("rb", buffering=0) as src:
        require(invoke(["-m1", "-A1", "q"], stdin=src)[0] == 0, "Context match")
        require(src.read() == b"context\r\n", "Did not rewind context")


if __name__ == "__main__":
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch, machine, digest = ARCH[os.environ["RUNNER_ARCH"]]
    phase = sys.argv[1]
    require(phase in ("release", "before", "after"), "Unknown phase")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        exe = microsoft(root, arch, digest) if phase == "release" else Path(sys.argv[2]).resolve(strict=True)
        pe(exe, machine)
        check([exe, "grep"] if exe.name == "coreutils.exe" else [exe], root, phase)
