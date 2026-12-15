"""Check byte streams and whether an embedding process survives comparison errors."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from test_mktemp import ARCH, RELEASE, microsoft, require


def pe(binary, machine):
    with binary.open("rb") as f:
        f.seek(0x3C)
        f.seek(struct.unpack("<I", f.read(4))[0])
        require(f.read(6) == b"PE\0\0" + struct.pack("<H", machine), "Wrong architecture")


def invoke(cmd, data=b"", **kwargs):
    result = subprocess.run(cmd, input=data, capture_output=True, timeout=20, **kwargs)
    require(result.returncode == 0, "Process failed")
    return result.stdout


def check(root, original, rev, host, uniq):
    clean = {k: v for k, v in os.environ.items()
             if k.upper() != "LANG" and not k.upper().startswith("LC_")}
    utf = dict(clean, LC_ALL="C.UTF-8")
    value = "aשלום🙂".encode()
    reverse = "🙂םולשa".encode()
    raw = value[::-1]
    lf = b"\n"
    require(invoke([original], value, env=utf) == raw, "Baseline changed")
    for env, expected in [
        (utf, reverse),
        (dict(clean, LC_ALL="C", LC_CTYPE="C.UTF-8"), raw),
        (dict(clean, LC_ALL="", LC_CTYPE="he_IL.UTF-8", LANG="C", LC_COLLATE="C"), reverse),
        (dict(clean, LANG="C.utf8@variant"), reverse),
        (clean, reverse if sys.platform == "win32" else raw),
    ]:
        require(invoke([rev], value, env=env) == expected, "Locale handling")
    for args, data, expected in [
        ([], b"", b""),
        ([], value + b"\r\n", b"\r" + reverse + lf),
        (["-0"], value + b"\0x\ny", reverse + b"\0y\nx"),
        ([], b"\xffx\n" + value, b"x\xff\n" + reverse),
        ([], b"a" * 65535 + value, reverse + b"a" * 65535),
    ]:
        require(invoke([rev, *args], data, env=utf) == expected, "Record handling")
    line = value + lf
    first = invoke([rev], line * 2, env=clean if sys.platform == "win32" else utf)
    require(first == (reverse + lf) * 2, "First stage")
    middle = invoke(uniq, first)
    require(middle == reverse + lf, "Duplicate removal")
    last = invoke([rev], middle, env=utf)
    require(last == line, "Round trip")
    # Keep the stage checks above. Two incorrect byte reversals could cancel out.
    env = clean if sys.platform == "win32" else utf
    with (root / "source").open("w+b") as src:
        src.write(line * 2)
        src.seek(0)
        with subprocess.Popen([rev], stdin=src, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=env) as left:
            with subprocess.Popen(uniq, stdin=left.stdout, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as center:
                left.stdout.close()
                right = subprocess.run([rev], stdin=center.stdout, capture_output=True,
                                       env=env, timeout=20)
                center.stdout.close()
                require(left.wait(timeout=20) == center.wait(timeout=20) == right.returncode == 0,
                        "Native pipeline status")
                require(right.stdout == line, "Native pipeline bytes")
    (root / "input").write_bytes(right.stdout)
    (root / "expected").write_bytes(line)
    (root / "different").write_bytes(first)
    output = invoke([host], cwd=root)
    require(output.splitlines()[-1:] == [b"HOST_RETURNED"], "Caller exited early")


def main():
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch, machine, digest = ARCH[os.environ["RUNNER_ARCH"]]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ms = microsoft(root, arch, digest)
        original = Path("baseline.exe").resolve()
        rev = Path("util-linux/target/debug/rev.exe").resolve()
        host = Path("compare_host.exe").resolve()
        for binary in [ms, original, rev, host]:
            pe(binary, machine)
        check(root, original, rev, host, [ms, "uniq"])
        print(f"{arch} Microsoft {RELEASE} hash and PE checks passed")
        print("Baseline, locale defaults, UTF-8, raw bytes, CRLF, NUL and uniq passed")
        print("Native three-process pipeline passed")
        print("External diff and cmp caller returned after all ten calls")


if __name__ == "__main__":
    main()
