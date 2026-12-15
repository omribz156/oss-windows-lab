"""Windows stream checks for upstream and the embedded utilities."""
import os
from pathlib import Path
import subprocess
import sys

from test_compare_install import exercise
from test_installer import require
from test_mktemp import ARCH, microsoft
import tempfile

PROBE = r"""
$ErrorActionPreference = 'Stop'
$body = (Get-Command PSConsoleHostReadLine -CommandType Function).ScriptBlock.ToString()
$reader = '[Microsoft.PowerShell.PSConsoleReadLine]::ReadLine($host.Runspace, $ExecutionContext, $lastRunStatus)'
if (!$body.Contains($reader)) { exit 11 }
$rewrite = [scriptblock]::Create($body.Replace($reader, '$script:sample'))
$script:sample = "rev 'names file' | hexdump -C"
$line = & $rewrite
if (!$line.Contains('rev.cmd') -or !$line.Contains('hexdump.cmd')) { exit 12 }
$out = & ([scriptblock]::Create($line))
if ($LASTEXITCODE -ne 0 -or $out[-1] -ne '00000005' -or !$out[0].Contains('63 62 61 0d 0a')) { exit 13 }
"""


def probe_closed_pipe(cmd, before):
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as dst:
        result = subprocess.run(cmd, input=b"abc\n", stdout=dst, stderr=subprocess.PIPE, timeout=15)
    require(result.returncode == (0 if before else 1), f"Closed pipe status {result.returncode}")
    require(bool(result.stderr) != before and b"panicked" not in result.stderr, "Pipe diagnostic")


def upstream(phase, root):
    binaries = Path(root).resolve()
    dump = binaries / "hexdump.exe"
    rev = binaries / "rev.exe"
    p = subprocess.run([dump, "-C"], input=b"\x01AB\xff", capture_output=True, timeout=15)
    if phase == "before":
        require(p.returncode != 0 and b"/dev/stdin" in p.stderr, "Recheck original pipe error")
    else:
        require(p.returncode == 0 and b"01 41 42 ff" in p.stdout and not p.stderr, "Pipe read")
    probe_closed_pipe([rev], phase == "before")
    print(f"Verified {phase} pipe input and closed output statuses", flush=True)


def scenarios(root, command):
    clean = {k: v for k, v in os.environ.items()
             if k.upper() != "LANG" and not k.upper().startswith("LC_")}
    (root / "names file").write_bytes(b"abc\r\n")
    (root / "bytes").write_bytes(bytes(range(256)))
    def invoke(name, args=(), data=b"", env=None, source=None):
        p = subprocess.run([*command(name), *args], cwd=root, stdin=source, input=None if source else data,
                           capture_output=True, timeout=15, env=env or clean)
        require(p.returncode == 0 and not p.stderr, f"{name} returned {p.returncode}")
        return p.stdout

    for name in ("hexdump", "rev"):
        require(name.encode() in invoke(name, ["--help"]), "Missing help")
        require(invoke(name) == b"", "Empty input")
    for index, (data, result) in enumerate([
        (b"hello\nlast", b"olleh\ntsal"), (b"\r\nab\r\ncd\n", b"\r\nba\r\ndc\n"),
        (b"a\rb", b"b\ra"), (b"ab\r", b"\rba"), (b"\xffx\r\n", b"x\xff\r\n"),
        (b"x"*65537 + b"z\n", b"z" + b"x"*65537 + b"\n"),
        ("\u05d0\u05d1\U0001f642\r\n".encode(), "\U0001f642\u05d1\u05d0\r\n".encode()),
    ]):
        require(invoke("rev", data=data) == result, f"Record {index}")
    require(invoke("rev", ["names file"]) == b"cba\r\n", "Named input")
    require(invoke("rev", ["-0"], b"ab\r\n\0cd") == b"\n\rba\0dc", "NUL data")
    require(invoke("rev", data=b"\xc3\xa9\n", env=dict(clean, LC_ALL="C")) == b"\xa9\xc3\n", "C locale")
    probe_closed_pipe(command("rev"), False)
    probe = ["-C", "-s", "2", "-n", "3"]
    first = invoke("hexdump", probe, bytes(range(12)))
    require(b"02 03 04" in first and first.endswith(b"00000005\n"), "Skip or limit")
    with (root / "bytes").open("rb") as source:
        require(invoke("hexdump", probe, source=source) == first, "Redirected file")
    require(invoke("hexdump", [*probe, "bytes"]) == first, "Named input")
    require(invoke("hexdump", ["-C", "-s", "100"], b"ABC") == b"00000064\n", "Past pipe end")
    require(invoke("hexdump", ["-C"], bytes(range(256))) ==
            invoke("hexdump", ["-C", "bytes"]), "All byte values")
    require(b"\n*\n" in invoke("hexdump", data=b"A"*48), "Squeezing")
    require(b"\n*\n" not in invoke("hexdump", ["-v"], b"A"*48), "Verbose")


if __name__ == "__main__":
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    if sys.argv[1:] == ["released-help"]:
        arch, _, digest = ARCH[os.environ["RUNNER_ARCH"]]
        with tempfile.TemporaryDirectory() as tmp:
            exe = microsoft(Path(tmp), arch, digest)
            for name in ("cat", "head", "ls"):
                direct = subprocess.check_output([exe, name, "--help"], timeout=15)
                for flag in ("-h", "--help"):
                    alternate = subprocess.check_output([exe, flag, name], timeout=15)
                    require(direct == alternate, f"Release help differs for {name} {flag}")
                first = next(line for line in direct.splitlines() if line.startswith(b"Usage:"))
                require(first.split()[1] == name.encode(), f"Unexpected usage name for {name}")
                print(f"Verified release usage and both help flags for {name}", flush=True)
    elif len(sys.argv) == 3 and sys.argv[1] in ("before", "after"):
        upstream(*sys.argv[1:])
    else:
        exercise(("rev", "hexdump"), scenarios, PROBE)
