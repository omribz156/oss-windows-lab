"""Exercise install using synthetic build outputs on native Windows."""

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


def exercise(executable, prefix):
    with TemporaryDirectory() as directory:
        root = Path(directory)

        def run(*args, success=True):
            result = subprocess.run(
                [executable, *prefix, *args], capture_output=True, cwd=root, timeout=15
            )
            require((result.returncode == 0) == success, "Unexpected command status")
            return result.stdout

        help_text = run("--help")
        for flag in (b"--owner", b"--group", b"--mode", b"--context", b"--strip"):
            require(flag not in help_text, "Unsupported flag advertised")
        require(b"--target-directory" in help_text, "Missing supported flag")

        data = bytes(range(256)) * 257
        source = root / "source.bin"
        source.write_bytes(data)
        timestamp = 1_700_000_000
        os.utime(source, (timestamp, timestamp))
        dest = root / "build output" / "data" / "résumé.bin"
        run("-Dpv", source, dest)
        require(dest.read_bytes() == data, "Unexpected installed bytes")
        require(dest.stat().st_mtime == timestamp, "Modification time mismatch")

        # Comparing an unchanged file must not replace it.
        os.utime(dest, (timestamp - 10, timestamp - 10))
        run("-C", source, dest)
        require(dest.stat().st_mtime == timestamp - 10, "Rewrote an identical file")
        source.write_bytes(b"replacement")
        run("-b", source, dest)
        require(dest.read_bytes() == b"replacement", "Did not replace file")
        require(Path(str(dest) + "~").read_bytes() == data, "Backup mismatch")
        run("-d", "one/two", r"three\four")
        require((root / "one/two").is_dir() and (root / "three/four").is_dir(),
                "Directory creation failed")
        run("-D", "-t", "package/bin", source, dest)
        for item in (source, dest):
            require((root / "package/bin" / item.name).read_bytes() == b"replacement",
                    "Multi-source copy failed")

        run("source.bin", "SOURCE.BIN", success=False)
        run("-T", "source.bin", "one", success=False)
        run("absent", dest, success=False)
        run("source.bin", "absent/sub/file", success=False)
        run("-D", "source.bin", "source.bin/sub/file", success=False)
        run("source.bin", "missing" + os.sep, success=False)
        require(not (root / "missing").exists(), "Created a file for a directory operand")
        dest.write_bytes(b"unchanged")
        for option in (["-m", "755"], ["-o", "owner"], ["-g", "group"], ["-s"], ["-Z"]):
            run(*option, source, dest, success=False)
        require(dest.read_bytes() == b"unchanged", "Invalid option modified destination")
        require(source.read_bytes() == b"replacement", "Modified the source")


if __name__ == "__main__":
    standalone, multicall = map(Path, sys.argv[1:3])
    for binary, prefix in [(standalone, []), (multicall, ["install"])]:
        verify_machine(binary, sys.argv[3])
        exercise(binary.resolve(), prefix)
        print("Verified", binary.name, "on", sys.argv[3])
