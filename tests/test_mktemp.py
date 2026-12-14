"""Compare Windows directory selection with synthetic inputs in an isolated folder."""
import hashlib
import io
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

RELEASE = "2026.9.3"
ARCH = {
    "X64": ("x64", 0x8664, "e01a35c1856991e313564f02b540c6079274f0ecb3be22de764edd5341eabfaa"),
    "ARM64": ("arm64", 0xaa64, "0ab345dc2b27a8563322ea351f99120e2b2e831f844f16c7b1a1620a20d837d1"),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def microsoft(root, arch, digest):
    url = (f"https://github.com/microsoft/coreutils/releases/download/v{RELEASE}/"
           f"coreutils-{RELEASE}-{arch}.zip")
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
    require(hashlib.sha256(data).hexdigest() == digest, "Release hash mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        [entry] = [name for name in archive.namelist() if Path(name).name.lower() == "coreutils.exe"]
        binary = root / "coreutils.exe"
        binary.write_bytes(archive.read(entry))
        return binary


def check(binary, machine, root, patched):
    with binary.open("rb") as f:
        f.seek(0x3c)
        f.seek(struct.unpack("<I", f.read(4))[0])
        require(f.read(6) == b"PE\0\0" + struct.pack("<H", machine), "Unexpected binary architecture")

    def invoke(args, directory="preferred", expected=None):
        env = dict(os.environ, TMP=str(root / "native"), TEMP=str(root / "other"))
        if directory is None:
            env.pop("TMPDIR", None)
        else:
            env["TMPDIR"] = str(root / directory) if directory else ""
        proc = subprocess.run([binary, "mktemp", *args], cwd=root, env=env,
                              capture_output=True, timeout=15)
        if expected is None:
            require(proc.returncode == 1 and not proc.stdout, "Missing directory must fail")
            return
        require(proc.returncode == 0 and not proc.stderr, "Unexpected command failure")
        item = root / proc.stdout.decode("utf-8").strip()
        require(item.parent == root / expected, "Unexpected parent folder")
        require(item.is_dir() if "-d" in args else item.is_file(), "Missing item")

    default = "preferred" if patched else "native"
    invoke([], expected=default)
    invoke(["--tmpdir", "fileXXX"], expected=default)
    invoke(["-d", "-t", "-p", "explicit", "dirXXX"], expected=default)
    invoke(["-p", "explicit", "fileXXX"], expected="explicit")
    invoke(["fileXXX"], expected=".")
    invoke([], None, "native")
    invoke([], "", "native")
    if patched:
        invoke([], "missing")
        invoke(["-d"], "with spaces", "with spaces")


def main():
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch, machine, digest = ARCH[os.environ["RUNNER_ARCH"]]
    require(sys.argv[1] in ("before", "after"), "Specify phase")
    patched = sys.argv[1] == "after"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ["preferred", "native", "other", "explicit", "with spaces"]:
            (root / name).mkdir()
        if not patched:
            check(microsoft(root, arch, digest), machine, root, False)
            print(f"Microsoft {RELEASE} {arch} verified by hash and PE, prefers TMP")
        check(Path("source/target/debug/coreutils.exe").resolve(), machine, root, patched)
        print(arch, "patched precedence and fallback passed" if patched else "upstream prefers TMP")


if __name__ == "__main__":
    main()
