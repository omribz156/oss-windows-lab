"""Exercise reported Windows command lines with generated files and the release ZIP."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from test_mktemp import ARCH, RELEASE, microsoft, require
from test_text_pipeline import pe


def check(binary, work):
    def call(*args, status=0, data=b""):
        proc = subprocess.run([binary, *args], cwd=work, input=data, capture_output=True, timeout=40)
        require(proc.returncode == status and not proc.stderr, f"{args[0]} status {proc.returncode}")
        return proc.stdout

    names = set(call("--list").splitlines())
    require({b"true", b"false", b"yes"} <= names, "Missing utility")
    require(call("true") == call("false", status=1) == b"", "Unexpected output")
    with subprocess.Popen([binary, "yes", "ok"], cwd=work, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as p:
        try:
            require(p.stdout.read(9) == b"ok\n" * 3, "Unexpected yes output")
        finally:
            p.kill()
            p.wait(timeout=5)
    print("Verified true status 0, false status 1, yes ok repeats", flush=True)

    directory = work / "dir"
    directory.mkdir()
    (directory / "file").write_bytes(b"content\n")
    plain = call("find", ".", "-type", "f", "-print")
    require(plain.splitlines() == [b".\\dir\\file"], "Plain path")
    require(call("xargs", data=plain).splitlines() == [b".dirfile"], "Recheck ordinary escapes")
    (directory / "two words").write_bytes(b"content\n")
    paths = call("find", ".", "-type", "f", "-print0")
    require(set(paths.split(b"\0")) == {b"", b".\\dir\\file", b".\\dir\\two words"}, "File list")
    require(call("xargs", "-0", "-n", "1", data=paths).splitlines() == paths[:-1].split(b"\0"),
            "Round trip")
    print("Verified ordinary escapes and two NUL-delimited Windows paths", flush=True)

    # Use the README pipeline verbatim, with a synthetic tree and an explicit PATH.
    env = dict(os.environ, PATH=str(binary.parent) + os.pathsep + os.environ["PATH"])
    example = "coreutils.exe find . -type f -print0 | coreutils.exe xargs -0 -n 1"
    for host in ([os.environ["COMSPEC"], "/d", "/c"], ["pwsh.exe", "-NoProfile", "-Command"]):
        p = subprocess.run([*host, example], cwd=work, env=env, capture_output=True, timeout=15)
        require(not p.stderr and p.returncode == 0 and sorted(p.stdout.splitlines()) ==
                sorted(paths[:-1].split(b"\0")), "Shell pipeline failed")
    print("Verified CMD and PowerShell README pipeline", flush=True)

    # Force multiple invocations with a command line well past 32K.
    src = work / "src"
    src.mkdir()
    expected = set()
    for i in range(1200):
        p = src / f"input {i:04} with spaces.json"
        p.write_bytes(b"centoscript-transform-named-subexpression\n")
        expected.add(str(p.relative_to(work)).encode())
    raw = call("find", "src", "-name", "*.json", "-print0")
    require(len(raw) > 32767 and len(raw.split(b"\0")) == len(expected) + 1, "Long input")
    # Give grep an absolute executable path. No other grep on PATH can be selected.
    out = call("xargs", "-0", str(binary), "grep", "-l", "centoscript-transform-named-subexpression", data=raw)
    lines = call("cat", data=out).splitlines()
    require(len(lines) == len(expected) and set(lines) == expected, "Missing or duplicate matching paths")
    print(f"Verified {len(lines)} spaced paths via find, xargs, grep and cat. Input bytes={len(raw)}")


if __name__ == "__main__":
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch, machine, digest = ARCH[os.environ["RUNNER_ARCH"]]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        exe = microsoft(root, arch, digest)
        pe(exe, machine)
        work = root / "work"
        work.mkdir()
        print(f"Verified Microsoft ZIP {RELEASE} {arch}", flush=True)
        check(exe, work)
