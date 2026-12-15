"""Check PowerShell selection on clean and upgraded disposable Windows hosts."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from test_installer import (APP_KEY, BASELINE, INNO, INNO_SHA, RELEASE, SILENT,
                            UNINSTALL, fetch, fresh_env, paths, registry, require, run)
from test_text_pipeline import pe

# Feed fixed input into the installed function without needing an interactive host.
# No captured line, executable output or profile contents go into the public log.
PROBE = r"""
$ErrorActionPreference = 'Stop'
$body = (Get-Command PSConsoleHostReadLine -CommandType Function).ScriptBlock.ToString()
$reader = '[Microsoft.PowerShell.PSConsoleReadLine]::ReadLine($host.Runspace, $ExecutionContext, $lastRunStatus)'
if (!$body.Contains($reader)) { exit 11 }
$rewrite = [scriptblock]::Create($body.Replace($reader, '$script:sample'))
$script:sample = '9, 2, 11 | sort'
$line = & $rewrite
if ($env:MODE -eq 'normal') {
    if ($line -notlike '*sort.cmd*') { exit 12 }
} else {
    if ($line -cne $script:sample) { exit 13 }
    if ((Get-Alias sort).Definition -ne 'Sort-Object') { exit 14 }
    if ((9, 2, 11 | sort) -join ',' -ne '2,9,11') { exit 15 }
}
foreach ($suffix in @('sort.exe','sort.cmd','Sort.EXE')) {
    $script:sample = "$suffix -n 'file name'"
    $line = & $rewrite
    if ($env:MODE -eq 'off') {
        if ($line -cne $script:sample) { exit 16 }
    } elseif ($line -notlike '*sort.cmd*' -or !$line.Contains('"file name"')) { exit 17 }
}
$script:sample = 'cat data | sort'
$line = & $rewrite
if ($line -notlike '*cat.cmd*') { exit 18 }
if (($env:MODE -eq 'normal') -ne ($line -like '*sort.cmd*')) { exit 19 }
$script:sample = 'la'
if ((($env:LS_OFF -eq 'yes') -eq ((& $rewrite) -like '*ls.cmd*'))) { exit 20 }
"""

def main():
    if (sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch"):
        raise SystemExit("Requires a disposable GitHub-hosted Windows runner")
    arch = {"X64": "x64", "ARM64": "arm64"}[os.environ["RUNNER_ARCH"]]
    target = {"arm64": "aarch64", "x64": "x86_64"}[arch] + "-pc-windows-msvc"
    require(target == os.environ["TARGET"], "Runner architecture mismatch")
    source = Path.cwd() / "source"
    binary = source / "target" / target / "release/coreutils.exe"
    pe(binary, {"x64": 0x8664, "arm64": 0xAA64}[arch])
    app = Path(os.environ.get("ProgramW6432", os.environ["ProgramFiles"])) / "coreutils"
    require(not app.exists() and not registry(APP_KEY) and not registry(UNINSTALL),
            "Refusing to touch an existing Coreutils install")
    original_path = paths()
    shell = [shutil.which("pwsh.exe"), "-NoLogo", "-NonInteractive"]
    profile = Path(run("profile location", shell + ["-NoProfile", "-Command",
                       "[Console]::Write($PROFILE.CurrentUserCurrentHost)"]).decode("utf-8"))
    marker = "60b36fc6-2d59-49df-be51-28dd2f4c3c9a"

    def profile_text():
        return profile.read_text(encoding="utf-8-sig").strip() if profile.is_file() else ""

    original_profile = profile_text()
    require(marker not in original_profile, "Existing Coreutils profile")
    work = Path(tempfile.mkdtemp(dir=os.environ["RUNNER_TEMP"]))
    compiler = work / "compiler"
    old = work / "baseline.exe"
    candidate = work / "candidate.exe"
    fetch(INNO, work / "inno.exe", INNO_SHA)
    fetch(f"https://github.com/microsoft/coreutils/releases/download/v{RELEASE}/coreutils-{RELEASE}-{arch}.exe",
          old, BASELINE[arch])
    print("Verified Inno Setup and official baseline hashes", flush=True)
    run("Inno Setup installation", [work / "inno.exe", *SILENT, "/CURRENTUSER",
                                    "/NOICONS", f"/DIR={compiler}"])
    platform = "arm64" if arch == "arm64" else "x64os"
    version = RELEASE + ".1"
    run("Inno compiler", [compiler / "ISCC.exe", "/Q", f"/DAppVersion={version}",
                          f"/DArchitecturesAllowed={platform}", f"/DSource={binary}",
                          f"/O{work}", "/Fcandidate", "coreutils.iss"], cwd=source, timeout=180)
    manager = app / "bin/coreutils-manager.exe"
    setting = "DisabledPowerShellAliases"

    def install(setup, expected):
        run("Coreutils setup", [setup, *SILENT, "/TASKS=addtopath", f"/DIR={app}"], cwd=work)
        require(registry(UNINSTALL, "DisplayVersion") == expected, "Installed version mismatch")
        require(paths().count(os.path.normcase(str(app / "bin"))) == 1, "Unexpected PATH count")
        require(profile_text().count(marker) == 2, "Missing or duplicated integration")

    def check(mode, ls_off=False):
        label = "PowerShell selection " + mode
        run(label, shell + ["-Command", PROBE], cwd=work,
            env=dict(fresh_env(), MODE=mode, LS_OFF="yes" if ls_off else "no"))
        status = run("status", [manager, "status"])
        row = next(x.split(maxsplit=1)[1] for x in status.splitlines() if x.split()[0] == b"sort")
        require(row == {"normal": b"enabled", "off": b"disabled",
                        "explicit": b"enabled (PowerShell alias disabled)"}[mode], "Incorrect status")
        exe = app / "bin/sort.exe"
        cmd = app / "cmd/sort.cmd"
        require(exe.exists() == cmd.exists() == (mode != "off"), "Wrong executable state")
        if mode != "off":
            require(exe.samefile(cmd) and exe.samefile(app / "coreutils.exe"), "Unexpected link target")
            result = run("numeric sort", [exe, "-n"], data=b"9\n2\n11\n")
            require(result.splitlines() == [b"2", b"9", b"11"], "Unexpected numeric sort")

    def change(*args):
        run("manager " + args[0], [manager, *args], cwd=work)

    try:
        install(old, RELEASE)
        change("disable", "wc")
        install(candidate, version)
        require(registry(APP_KEY, "DisabledUtilities") == ["wc"], "Upgrade lost old setting")
        check("normal")
        for action in ("enable", "disable"):
            require(b"--powershell-only" in run("help", [manager, action, "--help"]), "Missing help")
        opt = "--powershell-only"
        bad = subprocess.run([manager, "disable", opt, "sort", "not-a-utility"],
                             capture_output=True, timeout=15)
        require(bad.returncode != 0 and not registry(APP_KEY, setting), "Partial update")
        check("normal")
        change("disable", opt, "sort", "ls")
        change("disable", opt, "sort")
        require(set(registry(APP_KEY, setting)) == {"ls", "sort"}, "Missing multi-selection")
        require(registry(APP_KEY, "DisabledUtilities") == ["wc"], "Changed old setting")
        check("explicit", True)
        print("Verified upgrade, help, invalid input, repeated selection and mixed pipelines", flush=True)
        install(candidate, version)
        check("explicit", True)
        change("enable", opt, "ls")
        check("explicit")
        change("disable", "sort")
        check("off")
        change("enable", "sort")
        check("explicit")
        change("enable", opt, "sort")
        require(not registry(APP_KEY, setting), "Stale explicit-only value")
        check("normal")
        change("disable", opt, "sort")
        print("Verified persistence, full disable and enable, restoration and links", flush=True)
    finally:
        if app.exists() and registry(UNINSTALL):
            uninstallers = list(app.glob("unins*.exe"))
            require(len(uninstallers) == 1, "Missing or ambiguous uninstaller")
            run("Coreutils uninstall", [uninstallers[0], *SILENT], cwd=work)
            for _ in range(60):
                if not app.exists() and not registry(UNINSTALL):
                    break
                time.sleep(0.5)
            require(not app.exists() and not registry(APP_KEY) and not registry(UNINSTALL),
                    "Coreutils files or registry keys remain")
            require(paths() == original_path and profile_text() == original_profile,
                    "PATH or profile differs after uninstall")
            print("Verified uninstall, PATH, registry and profile cleanup", flush=True)


if __name__ == "__main__":
    main()
