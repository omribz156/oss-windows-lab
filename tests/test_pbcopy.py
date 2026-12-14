"""Copy and round-trip synthetic data. Run only on a disposable hosted runner."""
import ctypes
import os
from pathlib import Path
import sys
import tempfile

from test_pbpaste import expect, run


def main(binary):
    if (sys.platform != "win32" or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_ACTIONS") != "true"):
        raise SystemExit("This test replaces clipboard contents on hosted Windows runners only")

    user = ctypes.WinDLL("user32", use_last_error=True)
    copy = [str(binary), "pbcopy"]
    paste = [str(binary), "pbpaste"]
    shell = ["pwsh.exe", "-NoProfile", "-NonInteractive", "-STA", "-Command"]
    forms = "$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Windows.Forms; "
    clear = shell + [forms + "[System.Windows.Forms.Clipboard]::Clear()"]

    def check_text(expected):
        # Use a different implementation to catch symmetric conversion errors.
        # Compare in the child so even failure messages contain no clipboard bytes.
        command = forms + """
        $actual = [System.Windows.Forms.Clipboard]::GetText()
        $stream = [IO.MemoryStream]::new()
        [Console]::OpenStandardInput().CopyTo($stream)
        $wanted = [Text.Encoding]::UTF8.GetString($stream.ToArray())
        if (![string]::Equals($actual, $wanted, [StringComparison]::Ordinal)) { exit 1 }
        """
        expect(run(shell + [command], data=expected.encode()), b"")

    if b"pbcopy" not in run([str(binary), "--list"]).splitlines():
        raise RuntimeError("Missing pbcopy registration")
    run(clear)
    try:
        for source, native, output in [
            ("seed", "seed", "seed"),
            ("", "", ""),
            ("a\nb\r\nc\r", "a\r\nb\r\nc\r", "a\nb\nc\r"),
            ("שלום🙂\n\n", "שלום🙂\r\n\r\n", "שלום🙂\n\n"),
        ]:
            expect(run(copy, data=source.encode()), b"")
            check_text(native)
            expect(run(paste), output.encode())
        before = user.GetClipboardSequenceNumber()
        for bad in [b"a\0b", b"bad\xff"]:
            expect(run(copy, data=bad, code=1), b"")
        expect(run(copy + ["extra"], code=2), b"")
        if not user.OpenClipboard(None):
            raise RuntimeError("Could not reserve clipboard")
        try:
            expect(run(copy, data=b"busy", code=1), b"")
            if b"UTF-8" not in run(copy + ["--help"]):
                raise RuntimeError("Missing help text")
        finally:
            user.CloseClipboard()
        if before != user.GetClipboardSequenceNumber():
            raise RuntimeError("Clipboard changed on failure")
        check_text("שלום🙂\r\n\r\n")

        with tempfile.TemporaryDirectory(dir=binary.parent) as tmp:
            for name in ("pbcopy", "pbpaste", "uniq"):
                os.link(binary, Path(tmp) / (name + ".exe"))
            cmd = ["cmd.exe", "/d", "/c"]
            expect(run(cmd + ["pbcopy.exe"], cwd=tmp, data=b"BUG-42\nBUG-42"), b"")
            check_text("BUG-42\r\nBUG-42")
            expect(run(cmd + ["pbpaste.exe | uniq.exe | pbcopy.exe"], cwd=tmp), b"")
            check_text("BUG-42\r\n")
            expect(run(paste), b"BUG-42\n")
            expect(run(shell + [r"& .\pbpaste.exe | .\pbcopy.exe; exit $LASTEXITCODE"], cwd=tmp), b"")
            check_text("BUG-42\r\n")
    finally:
        run(clear)
    print("Copy, independent reader, invalid input, busy clipboard and pipeline checks passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
