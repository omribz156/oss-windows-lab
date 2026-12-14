"""Verify recursive junction removal in a disposable Microsoft Coreutils build."""
import os
from pathlib import Path
import sys
import tempfile

from compare_windows import junctions
from test_mktemp import ARCH, require

if __name__ == "__main__":
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    phase = sys.argv[1]
    require(phase in ("before", "after"), "Unknown phase")
    arch, machine, _ = ARCH[os.environ["RUNNER_ARCH"]]
    binary = Path(sys.argv[2]).resolve(strict=True)
    with binary.open("rb") as f:
        f.seek(0x3c)
        f.seek(int.from_bytes(f.read(4), "little"))
        require(f.read(6) == b"PE\0\0" + machine.to_bytes(2, "little"), "Wrong PE architecture")
    with tempfile.TemporaryDirectory() as tmp:
        removed = junctions(binary, Path(tmp), f"{arch}-{phase}")
        require(removed == (phase == "after"), "Expected failure before and success after")
