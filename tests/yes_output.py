"""Windows-only, synthetic file, console and pipe checks for yes."""
import msvcrt
from pathlib import Path
import struct
import subprocess as sp
import sys
import tempfile


def check(ok, label):
    if not ok:
        raise SystemExit("Failed check: " + label)


def console(exe):
    with open("CONOUT$", "wb", buffering=0) as out:
        check(out.isatty(), "console handle")
        p = sp.run([exe, 'yes', '\ud800'], stdin=sp.DEVNULL, stdout=out,
                   stderr=sp.PIPE, timeout=8)
        check(p.returncode == 1 and b"utf-8" in p.stderr.lower(), "console diagnostic")


def file_check(exe, fixed):
    # Lock one byte past the first two buffers. Even an infinite producer
    # cannot grow this disposable file past the 64 KiB boundary.
    with tempfile.TemporaryDirectory() as base:
        dest = Path(base) / "records.bin"
        with dest.open("w+b", buffering=0) as guard:
            guard.seek(65536)
            msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                with dest.open("r+b", buffering=0) as out:
                    p = sp.run([exe, "yes", "\ud800"], stdout=out, stderr=sp.PIPE,
                               stdin=sp.DEVNULL, timeout=8)
            finally:
                guard.seek(65536)
                msvcrt.locking(guard.fileno(), msvcrt.LK_UNLCK, 1)
        check(p.returncode == 1, "bounded write")
        check(dest.stat().st_size <= 65536, "file bound")
        data = dest.read_bytes()
        if fixed:
            check(data == b"\xed\xa0\x80\n" * 16384, "complete file records")
        else:
            check(not data and b"utf-8" in p.stderr.lower(), "original file rejection")


def pipe_check(exe, arg, fixed):
    with sp.Popen([exe, "yes", arg, "bar"], stdout=sp.PIPE, stderr=sp.PIPE,
                  stdin=sp.DEVNULL) as child:
        data = child.stdout.read(131072)
        child.stdout.close()
        try:
            code = child.wait(timeout=8)
        except sp.TimeoutExpired:
            child.kill()
            raise SystemExit("Timed out after closing the pipe")
        err = child.stderr.read()
    line = (arg + " bar\n").encode("utf-8", "surrogatepass")
    if fixed:
        check(code == 0 and not err, "pipe close")
        check(data == (line * (131072 // len(line) + 1))[:131072], "pipe bytes")
    else:
        check(code == 1 and not data and b"utf-8" in err.lower(), "original pipe rejection")


def main():
    mode, path, target = sys.argv[1:]
    exe = Path(path).resolve()
    if mode == "console":
        console(exe)
        return
    fixed = mode == "after"
    check(mode in ("before", "after"), "mode")
    with exe.open("rb") as f:
        f.seek(60)
        f.seek(struct.unpack("<I", f.read(4))[0] + 4)
        expected = 0xAA64 if target.startswith("aarch64") else 0x8664
        check(struct.unpack("<H", f.read(2))[0] == expected, "target")
    for value in ["text", "📦", "שלום"]:
        pipe_check(exe, value, True)
    for value in ["\ud800", "\udfff", "a\ud800b", "📦\udfff", "\ud800 \ud800"]:
        pipe_check(exe, value, fixed)
    print(mode, "8 pipe cases passed", target)
    file_check(exe, fixed)
    print(mode, "bounded file check passed")
    p = sp.run([sys.executable, "-I", __file__, "console", exe, target],
               creationflags=sp.CREATE_NEW_CONSOLE, timeout=15)
    check(p.returncode == 0, "dedicated console")
    print(mode, "real console check passed")


if __name__ == "__main__":
    main()
