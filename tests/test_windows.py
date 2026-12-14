"""Run the public command tests with an explicit executable, never a PATH alias."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile


def check(command, output, cwd=None):
    result = subprocess.run(command, cwd=cwd, input=b"x\r\n", capture_output=True, timeout=30)
    actual = (result.returncode, result.stdout.replace(b"\r\n", b"\n"), result.stderr)
    if actual != (1, output, b""):
        raise RuntimeError(f"{command!r}: {actual!r}")


def main(binary):
    if os.name != "nt":
        raise SystemExit("Windows is required for this test")
    script = Path(__file__).with_name("Test-Tty.ps1").resolve()
    pwsh = ["pwsh.exe", "-NoProfile", "-NonInteractive", "-File", str(script),
            "-Binary", str(binary)]
    subprocess.run(pwsh, check=True, timeout=60)

    # A new console gives the child real console input even on a hosted runner.
    # Fail explicitly if the shell inherited redirected stdin instead.
    subprocess.run(pwsh + ["-Interactive"], check=True, timeout=60,
                   creationflags=subprocess.CREATE_NEW_CONSOLE)
    print("Windows console checks passed", flush=True)

    # Match the installer's hard-link layout without installing or changing PATH.
    with tempfile.TemporaryDirectory(dir=binary.parent) as temp:
        link = Path(temp) / "tty.exe"
        os.link(binary, link)
        for flags, output in [([], b"not a tty\n"), (["-s"], b"")]:
            check([str(link), *flags], output)
            check(["cmd.exe", "/d", "/c", "tty.exe", *flags], output, cwd=temp)
    print("Hard link and CMD checks passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
