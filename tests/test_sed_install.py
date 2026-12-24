"""Check sed through the Microsoft dispatcher, installer and Windows shells."""
import os
from pathlib import Path
import subprocess
import tempfile

from test_compare_install import exercise
from test_installer import fresh_env, require, run


# Feed only these two fixed inputs to the installed PowerShell rewrite.
PROBE = r"""
$ErrorActionPreference = 'Stop'
$body = (Get-Command PSConsoleHostReadLine -CommandType Function).ScriptBlock.ToString()
$read = '$line = & $script:__COREUTILS_PREV_READLINE__'
if (!$body.Contains($read)) { exit 11 }
$rewrite = [scriptblock]::Create($body.Replace($read, '$line = $script:sample'))
foreach ($name in @('sed', 'sed.exe')) {
    $script:sample = "$name 's/old value/new value/g' 'two words.txt'"
    $line = & $rewrite
    if (!$line.Contains('sed.cmd')) { exit 12 }
    $out = & ([scriptblock]::Create($line))
    if ($LASTEXITCODE -ne 0 -or $out -cne 'new value') { exit 13 }
}
"""


def check_program(root, command):
    def transform(args, data=b"", status=0):
        result = subprocess.run([*command, *args], input=data, cwd=root, timeout=15,
                                capture_output=True, env=dict(os.environ, LC_ALL="C.UTF-8"))
        require(result.returncode == status, "sed exit code " + str(status))
        if status == 0:
            require(not result.stderr, "unexpected diagnostic")
        else:
            require(bool(result.stderr), "missing diagnostic")
        return result.stdout

    help_text = transform(["--help"])
    require(b"sed" in help_text and b"--in-place" in help_text, "sed help")
    require(b"0.3.0" in transform(["--version"]), "sed version")
    cases = [
        (["s/old/new/g"], b"old old\n", b"new new\n"),
        (["s/old/new/g"], b"old\r\nold", b"new\r\nnew"),
        (["s/x/y/"], b"", b""),
        (["s/../ok/"], "אב\n".encode(), b"ok\n"),
        (["-n", "2,3p"], b"a\nb\nc\nd\n", b"b\nc\n"),
        (["-E", r"s/(a)=(.*)/\2:\1/"], b"a=red\n", b"red:a\n"),
        (["-e", "s/a/b/", "-e", "s/b/c/"], b"a\n", b"c\n"),
        (["-z", "s/X/Y/g"], b"X\0X\0", b"Y\0Y\0"),
        (["s/Z/end/"], b"x"*131071+b"Z\n", b"x"*131071+b"end\n"),
    ]
    for idx, (args, data, expected) in enumerate(cases):
        require(transform(args, data) == expected, "stream case " + str(idx))
    if os.getenv("CHECK_FINAL_RECORD") == "1":
        require(transform(["N"], b"unterminated") == b"unterminated", "N at EOF")
        require(transform(["N;D"], b"x\ny") == b"y", "N after D")
        with tempfile.TemporaryDirectory(dir=root) as folder:
            inputs = [Path(folder) / name for name in ("alpha file", "beta file")]
            for file in inputs:
                file.write_bytes(b"old\r\nold")
            transform(["-i.bak", "1s/old/new/", *map(str, inputs)])
            for file in inputs:
                require(file.read_bytes() == b"new\r\nold", "reset address between files")
                require(Path(str(file) + ".bak").read_bytes() == b"old\r\nold", "per-file backup")
        print("Verified unterminated records and separate in-place editing", flush=True)
    transform(["s/no-end"], status=1)
    transform(["p", "absent-file"], status=1)
    (root / "two words.txt").write_bytes(b"old value\n")
    (root / "script file").write_bytes(b"s/old/new/\n")
    require(transform(["-f", "script file", "two words.txt"]) == b"new value\n", "script file")
    with tempfile.TemporaryDirectory(dir=root) as d:
        path = Path(d) / "café שלום.txt"
        path.write_bytes(b"old\r\nold")
        require(not transform(["-i.bak", "s/old/new/g", str(path)]), "in-place output")
        require(path.read_bytes() == b"new\r\nnew", "in-place edit")
        require(Path(str(path) + ".bak").read_bytes() == b"old\r\nold", "exact backup")
    print("Verified streams, Unicode, script, errors, in-place and backup", flush=True)


def scenarios(root, command):
    sed = command("sed")
    check_program(root, sed)
    host = [sed[0]] if len(sed) > 1 else [sed[0].parent.parent / "coreutils.exe"]
    require(run("list", host + ["--list"]).splitlines().count(b"sed") == 1, "sed dispatch count")
    if len(sed) == 1:
        cmd = [os.environ["COMSPEC"], "/d", "/c", "sed.exe", "s/old/new/", "two words.txt"]
        require(run("CMD input", cmd, cwd=root, env=fresh_env()) == b"new value\n", "CMD edit")
    with tempfile.TemporaryDirectory(dir=root) as folder:
        cwd = Path(folder)
        for name in ["first file.txt", "second.txt"]:
            (cwd / name).write_bytes(b"old\n")
        records = run("find -print0", [*host, "find", ".", "-type", "f", "-print0"], cwd=cwd)
        require(records.count(b"\0") == 2, "two input paths")
        run("xargs -0", [*host, "xargs", "-0", "-n", "1", *sed, "-i", "s/old/new/"],
            cwd=cwd, data=records)
        require(all((cwd / f).read_bytes() == b"new\n" for f in ["first file.txt", "second.txt"]),
                "file pipeline")
        if os.getenv("CHECK_FINAL_RECORD") == "1":
            with subprocess.Popen([*host, "find", ".", "-type", "f", "-print0"], cwd=cwd,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as producer:
                result = subprocess.run([*host, "xargs", "-0", *sed, "-i", "s/new/pipe/"],
                                        cwd=cwd, stdin=producer.stdout, capture_output=True, timeout=30)
                require(producer.wait(timeout=30) == 0 and not producer.stderr.read(), "find producer")
                require(result.returncode == 0 and not result.stderr and not result.stdout, "pipe consumer")
            require(all((cwd / name).read_bytes() == b"pipe\n" for name in ("first file.txt", "second.txt")),
                    "direct file pipeline")
            print("Verified live find to xargs pipe", flush=True)
    print("Verified find, xargs and sed on two files", flush=True)


if __name__ == "__main__":
    exercise(("sed",), scenarios, PROBE)
