"""Compare blank records with explicit empty fields on the release and upstream."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from test_mktemp import ARCH, microsoft, require
from test_text_pipeline import pe


def check(binary, root, phase):
    cases = [
        ([], b"\n", b" \t\n", b"X\n", b"X X X\n"),
        (["-o", "auto"], b"\n", b"\n", b"X\n", b"X X X\n"),
        # The release does not pair a missing key with an explicitly empty key.
        (["-t,", "-o", "auto"], b"\n", b",\n", b"X,X\n", b"" if phase == "release" else b"X,X,X\n"),
        (["-z"], b"\0", b"\0", b"X\0", b"X X X\0"),
        (["-t,"], b",\n", b",\n", b"X,X,X\n", b"X,X,X\n"),
        ([], b"a k\n", b"b k\n", b"k a b\n", b"k a b\n"),
        (["-o", "0,1.1,2.1"], b"\n", b"\n", b"X X X\n", b"X X X\n"),
    ]
    for index, (opts, left, right, expected, original) in enumerate(cases):
        (root / "a").write_bytes(left)
        (root / "b").write_bytes(right)
        proc = subprocess.run([binary, "join", "-j2", "-e", "X", *opts, "a", "b"],
                              cwd=root, timeout=10, capture_output=True)
        require(proc.returncode == 0 and not proc.stderr, f"{phase} join error {index}")
        require(proc.stdout == (expected if phase == "after" else original),
                f"{phase} join mismatch {index}")
    print(f"Verified {phase} join cases={len(cases)}", flush=True)


if __name__ == "__main__":
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch, machine, digest = ARCH[os.environ["RUNNER_ARCH"]]
    phase = sys.argv[1]
    require(phase in ("release", "before", "after"), "Bad phase")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        binary = microsoft(root, arch, digest) if phase == "release" else Path(sys.argv[2]).resolve(strict=True)
        pe(binary, machine)
        check(binary, root, phase)
