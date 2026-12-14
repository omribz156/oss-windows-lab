"""Use synthetic data only on a disposable Windows runner. Never log clipboard bytes."""
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def run(command, *, code=0, cwd=None, data=b""):
    result = subprocess.run(command, cwd=cwd, input=data,
                            capture_output=True, timeout=30)
    if result.returncode != code or bool(result.stderr) != bool(code):
        raise RuntimeError(f"Unexpected status or diagnostics from {command[0]} ({result.returncode})")
    return result.stdout


def expect(output, expected):
    if output != expected:
        raise RuntimeError("Unexpected output (contents withheld)")


@contextmanager
def busy_clipboard(user):
    """Hold the clipboard with a distinct window and verify the reservation."""
    from ctypes import wintypes as win

    user.CreateWindowExW.argtypes = (
        win.DWORD, win.LPCWSTR, win.LPCWSTR, win.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        win.HWND, win.HMENU, win.HINSTANCE, win.LPVOID,
    )
    user.CreateWindowExW.restype = win.HWND
    user.OpenClipboard.argtypes = (win.HWND,)
    user.GetOpenClipboardWindow.restype = win.HWND
    user.DestroyWindow.argtypes = (win.HWND,)
    # HWND_MESSAGE creates a message-only window. A null handle would
    # leave us unable to check which window actually holds the clipboard.
    owner = user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, -3, None, None, None)
    if not owner:
        raise RuntimeError("Could not create clipboard test window")
    try:
        if not user.OpenClipboard(owner):
            raise RuntimeError("Could not reserve clipboard")
        try:
            if user.GetOpenClipboardWindow() != owner:
                raise RuntimeError("Test window did not acquire clipboard")
            yield
            if user.GetOpenClipboardWindow() != owner:
                raise RuntimeError("Test window lost its reservation")
        finally:
            user.CloseClipboard()
    finally:
        user.DestroyWindow(owner)


def main(binary):
    if (sys.platform != "win32" or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_ACTIONS") != "true"):
        raise SystemExit("This test replaces clipboard contents on hosted Windows runners only")

    shell = ["pwsh.exe", "-NoProfile", "-NonInteractive", "-STA", "-Command"]
    paste = [str(binary), "pbpaste"]
    user = ctypes.WinDLL("user32", use_last_error=True)

    def seed(operation):
        script = ("$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Windows.Forms; "
                  "[System.Windows.Forms.Clipboard]::" + operation)
        expect(run(shell + [script]), b"")

    if b"pbpaste" not in run([str(binary), "--list"]).splitlines():
        raise RuntimeError("Missing pbpaste registration")
    seed("Clear()")
    try:
        expect(run(paste), b"")
        seed("SetImage([System.Drawing.Bitmap]::new(1,1))")
        expect(run(paste), b"")
        seed('SetText("a`r`nb`r`n")')
        expect(run(paste), b"a\nb\n")
        seed('SetText("שלום🙂`r`nשלום🙂")')
        before = user.GetClipboardSequenceNumber()
        expected = "שלום🙂\nשלום🙂".encode()
        expect(run(paste), expected)
        expect(run(paste), expected)
        expect(run(paste + ["extra"], code=2), b"")
        with tempfile.TemporaryDirectory(dir=binary.parent) as tmp:
            link = Path(tmp) / "pbpaste.exe"
            os.link(binary, link)
            expect(run([str(link)]), expected)
            expect(run(["cmd.exe", "/d", "/c", "pbpaste.exe"], cwd=tmp), expected)
            # PowerShell 7.4+ preserves native bytes redirected to a file.
            run(shell + [r"& .\pbpaste.exe > out.txt; exit $LASTEXITCODE"], cwd=tmp)
            expect((Path(tmp) / "out.txt").read_bytes(), expected)
            os.link(binary, Path(tmp) / "uniq.exe")
            expect(run(["cmd.exe", "/d", "/c", "pbpaste.exe | uniq.exe"], cwd=tmp),
                   "שלום🙂\n".encode())
        if before != user.GetClipboardSequenceNumber():
            raise RuntimeError("Clipboard changed during read checks")
        with busy_clipboard(user):
            expect(run(paste, code=1), b"")
            if b"UTF-8" not in run(paste + ["--help"]):
                raise RuntimeError("Missing help text")
        expect(run(paste), expected)
    finally:
        seed("Clear()")
    print("Clipboard, hard link, CMD, PowerShell and contention checks passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
