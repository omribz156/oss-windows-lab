"""Isolated checks for Microsoft Coreutils issues 200 and 160."""
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

from test_mktemp import ARCH, microsoft, require


def junctions(binary, parent, label):
    work = parent / label
    target = work / "original"
    mirror = work / "mirror"
    target.mkdir(parents=True)
    mirror.mkdir()
    marker = target / "keep.txt"
    marker.write_bytes(b"preserve")
    for name in ("first", "second"):
        link = mirror / name
        task = subprocess.run([os.environ["COMSPEC"], "/d", "/c", "mklink", "/J",
                               f"mirror\\{name}", "original"], cwd=work,
                              capture_output=True, timeout=15)
        require(task.returncode == 0 and link.samefile(target)
                and link.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT,
                "Unable to set up synthetic junction")
    result = subprocess.run([binary, "rm", "-r", "mirror"], cwd=work, input=b"",
                            capture_output=True, timeout=15)
    require(marker.is_file() and marker.read_bytes() == b"preserve", "Target changed")
    removed = not mirror.exists()
    denied = b"permission denied" in result.stderr.lower()
    print(label, "rm exit", result.returncode, "permission denied", denied,
          "mirror removed", removed, "target intact")
    require((removed and result.returncode == 0 and not result.stderr)
            or (not removed and result.returncode == 1 and denied), "Unexpected rm outcome")
    return removed


def batching(binary, root):
    # NUL-delimited paths with spaces force quoting and multiple CreateProcess calls.
    names = [f"src\\with space\\item {i:04}.json" for i in range(3000)]
    expected = ("\n".join(names) + "\n").encode()
    reader = root / "reader.py"
    reader.write_text("import sys\nsys.stdout.buffer.write(('\\n'.join(sys.argv[1:]) + '\\n').encode())\n")
    result = subprocess.run([binary, "xargs", "-0", sys.executable, reader],
                            cwd=root, input=("\0".join(names) + "\0").encode(),
                            capture_output=True, timeout=45)
    require(result.returncode == 0 and not result.stderr and result.stdout == expected,
            "Incorrect xargs result")
    print("Microsoft xargs -0 preserved all 3000 spaced paths in order")


if __name__ == "__main__":
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch, _, digest = ARCH[os.environ["RUNNER_ARCH"]]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        release = microsoft(root, arch, digest)
        junctions(release, root, "Microsoft")
        junctions(Path("source/target/debug/coreutils.exe").resolve(strict=True), root, "upstream")
        batching(release, root)
