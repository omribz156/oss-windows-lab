"""Check a private build on a disposable hosted runner. No installer uploads."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from test_installer import (APP_KEY, BASELINE, INNO, INNO_SHA, RELEASE, SILENT, UNINSTALL,
                            digest, fetch, fresh_env, paths, registry, require, run)
from test_text_pipeline import pe

# Substitute fixed lines for keyboard input. No interactive history or profile output.
PROBE = r"""
$ErrorActionPreference = 'Stop'
$body = (Get-Command PSConsoleHostReadLine -CommandType Function).ScriptBlock.ToString()
$reader = '[Microsoft.PowerShell.PSConsoleReadLine]::ReadLine($host.Runspace, $ExecutionContext, $lastRunStatus)'
if (!$body.Contains($reader)) { exit 11 }
$rewrite = [scriptblock]::Create($body.Replace($reader, '$script:sample'))
Set-Alias -Name diff -Value Compare-Object -Scope Local -Force
$script:sample = 'diff a b'
if ((& $rewrite) -cne $script:sample) { exit 12 }
if ((diff a b).Count -ne 2) { exit 13 }
foreach ($name in @('diff.exe','cmp.exe')) {
    $script:sample = "$name 'one file' 'two file'"
    $line = & $rewrite
    if (!$line.Contains($name.Replace('.exe', '.cmd'))) { exit 14 }
    $null = & ([scriptblock]::Create($line))
    if ($LASTEXITCODE -ne 1) { exit 15 }
}
Remove-Item -LiteralPath Alias:diff -Force
$script:sample = "diff 'one file' 'one file'"
$line = & $rewrite
if (!$line.Contains('diff.cmd')) { exit 16 }
$null = & ([scriptblock]::Create($line))
exit $LASTEXITCODE
"""


def scenarios(root, command):
    left, right = "one file", "two file"
    (root / left).write_bytes(b"ok\nold\n")
    (root / right).write_bytes(b"ok\nnew\n")
    (root / "caf\u00e9").write_bytes(b"ok\nold\n")
    (root / "bytes1").write_bytes(b"\0a")
    (root / "bytes2").write_bytes(b"\0b")
    for name in ("diff", "cmp"):
        def check(args, expected, data=b""):
            p = subprocess.run([*command(name), *args], input=data, cwd=root,
                               capture_output=True, timeout=15)
            require(p.returncode == expected, f"{name} expected {expected}, got {p.returncode}")
            if expected < 2:
                require(not p.stderr, "Unexpected diagnostic")
            else:
                require(p.stderr, "Missing error diagnostic")
            return p.stdout

        require(check([left, "caf\u00e9"], 0) == b"", "Unicode operand mismatch")
        require(check(["-", left], 0, b"ok\nold\n") == b"", "Stdin mismatch")
        require(check(["--help"], 0).startswith(b"Usage: " + name.encode()), "Missing help")
        check([left, "absent"], 2)
        check(["--bad-option"], 2)
        check(["bytes1", "bytes2"], 1)
        if name == "diff":
            out = check(["-u", "-L", "left", "-L", "right", left, right], 1)
            require(out == b"--- left\n+++ right\n@@ -1,2 +1,2 @@\n ok\n-old\n+new\n", "Unified output")
            check(["-q", left, right], 1)
            check(["-r", "tree1", "tree2"], 1)
        else:
            require(check(["-s", left, right], 1) == b"", "Quiet comparison")
            require(check([left], 0, b"ok\nold\n") == b"", "Omitted second input")
            check(["-n", "1", "bytes1", "bytes2"], 0)


def exercise(names, verify, probe):
    require(sys.platform == "win32" and os.getenv("GITHUB_ACTIONS") == "true"
            and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch = {"X64": "x64", "ARM64": "arm64"}[os.environ["RUNNER_ARCH"]]
    target = {"arm64": "aarch64", "x64": "x86_64"}[arch] + "-pc-windows-msvc"
    require(target == os.environ["TARGET"], "Target mismatch")
    source = Path.cwd() / "source"
    binary = source / "target" / target / "release/coreutils.exe"
    pe(binary, {"x64": 0x8664, "arm64": 0xAA64}[arch])
    app = Path(os.environ.get("ProgramW6432", os.environ["ProgramFiles"])) / "coreutils"
    require(not app.exists() and not registry(APP_KEY) and not registry(UNINSTALL),
            "Refusing to change an existing installation")
    original = paths()
    shell = [shutil.which("pwsh.exe"), "-NoLogo", "-NonInteractive"]
    profile = Path(run("profile location", shell + ["-NoProfile", "-Command",
                       "[Console]::Write($PROFILE.CurrentUserCurrentHost)"]).decode("utf-8"))
    marker = "60b36fc6-2d59-49df-be51-28dd2f4c3c9a"

    def profile_text():
        return profile.read_text(encoding="utf-8-sig").strip() if profile.is_file() else ""

    def registered():
        # Restrict the check to the generated list. The alias guard also mentions diff.
        [entries] = [line.strip() for line in profile_text().splitlines()
                     if line.strip().startswith("[string[]]@(")]
        return {entry.strip("'") for entry in entries.removeprefix("[string[]]@(").removesuffix("),").split(",")}

    initial = profile_text()
    require(marker not in initial, "Existing integration")
    work = Path(tempfile.mkdtemp(dir=os.environ["RUNNER_TEMP"]))
    for i in ("1", "2"):
        tree = work / ("tree" + i)
        tree.mkdir()
        (tree / "item").write_text(i, encoding="ascii")
    verify(work, lambda name: [binary, name])
    for name in (*names, "cat", "head", "ls") if "rev" in names else names:
        text = run("multicall help", [binary, "--help", name], cwd=work)
        require(text == run("direct help", [binary, name, "--help"], cwd=work), f"Help differs for {name}")
        require(text == run("short help", [binary, "-h", name], cwd=work), f"Short help differs for {name}")
    print("Verified both dispatch help routes and multicall checks", flush=True)
    compiler = work / "compiler"
    old = work / "baseline.exe"
    candidate = work / "candidate.exe"
    fetch(INNO, work / "inno.exe", INNO_SHA)
    fetch(f"https://github.com/microsoft/coreutils/releases/download/v{RELEASE}/coreutils-{RELEASE}-{arch}.exe",
          old, BASELINE[arch])
    run("Inno setup", [work / "inno.exe", *SILENT, "/CURRENTUSER", "/NOICONS", f"/DIR={compiler}"])
    platform = "arm64" if arch == "arm64" else "x64os"
    version = RELEASE + ".1"
    run("Inno compiler", [compiler / "ISCC.exe", "/Q", f"/DAppVersion={version}",
                          f"/DArchitecturesAllowed={platform}", f"/DSource={binary}",
                          f"/O{work}", "/Fcandidate", "coreutils.iss"], cwd=source, timeout=180)

    def install(setup, expected):
        run("setup", [setup, *SILENT, "/TASKS=addtopath", f"/DIR={app}"], cwd=work)
        require(registry(UNINSTALL, "DisplayVersion") == expected, "Wrong package")
        require(paths().count(os.path.normcase(str(app / "bin"))) == 1, "PATH count")

    exe = app / "coreutils.exe"
    manager = app / "bin/coreutils-manager.exe"
    first_name = names[0]
    second_name = names[1] if len(names) > 1 else "cat"
    additions = {n.encode() for n in names}
    for upgrade in (False, True):
        try:
            if upgrade:
                install(old, RELEASE)
                previous = set(run("baseline", [exe, "--list"]).splitlines())
                require(not previous & additions, "Recheck release")
            install(candidate, version)
            require(digest(exe) == digest(binary), "Unexpected binary")
            current = set(run("list", [exe, "--list"]).splitlines())
            if upgrade:
                require(current == previous | additions, "Unexpected inventory change")
            require(profile_text().count(marker) == 2, "Profile section count")
            env = fresh_env()
            for name in names:
                link = app / "bin" / (name + ".exe")
                wrapper = app / "cmd" / (name + ".cmd")
                require(link.samefile(exe) and wrapper.samefile(exe), "Wrong hard links")
                require(name in registered(), "Profile registration")
                cmd = [os.environ["COMSPEC"], "/d", "/c", name + ".exe", "--help"]
                cmd_help = run("CMD help", cmd, cwd=work, env=env)
                direct = run("installed help", [link, "--help"])
                # uucore includes argv[0] in usage. CMD can pass a bare executable name.
                require(name.encode() in cmd_help and cmd_help.replace(bytes(link), link.name.encode()) ==
                        direct.replace(bytes(link), link.name.encode()), f"CMD command collision for {name}")
            verify(work, lambda name: [app / "bin" / (name + ".exe")])
            run("installed PowerShell", shell + ["-Command", probe], cwd=work, env=env)
            run("disable", [manager, "disable", first_name], cwd=work)
            require(not (app / f"bin/{first_name}.exe").exists() and not (app / f"cmd/{first_name}.cmd").exists()
                    and first_name not in registered() and second_name in registered() and (app / f"bin/{second_name}.exe").samefile(exe),
                    "Partial disable")
            run("enable", [manager, "enable", first_name], cwd=work)
            require((app / f"bin/{first_name}.exe").samefile(exe) and first_name in registered(), "Restore")
            print(f"Verified upgrade={upgrade} links, CLI, CMD, PowerShell and manager", flush=True)
        finally:
            if app.exists() and registry(UNINSTALL):
                [setup] = list(app.glob("unins*.exe"))
                run("uninstall", [setup, *SILENT], cwd=work)
                for _ in range(60):
                    if not app.exists() and not registry(UNINSTALL):
                        break
                    time.sleep(0.5)
                require(not app.exists() and not registry(APP_KEY) and not registry(UNINSTALL)
                        and paths() == original and profile_text() == initial, "Uninstall cleanup")
                print("Verified uninstall, registry, PATH and profile cleanup", flush=True)


if __name__ == "__main__":
    exercise(("diff", "cmp"), scenarios, PROBE)
