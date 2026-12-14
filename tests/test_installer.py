"""Exercise Microsoft's installer only on a disposable, standard Windows runner."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request


RELEASE = "2026.9.3"
BASELINE = {
    "x64": "5600caf3ea219274feb3e8f8b626a80263eb5c41d531e36a0acbc72cc670a229",
    "arm64": "88bf91c1fd430b59472230b6f131fc84046f9f6832557c5c26ca630edd2274a4",
}
INNO = "https://github.com/jrsoftware/issrc/releases/download/is-7_1_0/innosetup-7.1.0-x64.exe"
INNO_SHA = "0362a383ed217d4c4239b5933866dd96d3eb2102737da92f80f6057a4b40df2f"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
APP_KEY = r"SOFTWARE\Microsoft\coreutils"
UNINSTALL = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
             r"\{84814416-E113-451B-B34C-95A3B4A259A1}_is1")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(label, args, *, cwd=None, env=None, data=b"", timeout=90):
    # Never echo captured clipboard, profile, PATH or installer output into public logs.
    try:
        proc = subprocess.run(args, input=data, capture_output=True, cwd=cwd,
                              env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{label} timed out") from None
    require(proc.returncode == 0, f"{label} failed with exit {proc.returncode}")
    return proc.stdout


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def fetch(url, dest, expected):
    with urllib.request.urlopen(url, timeout=60) as response, dest.open("xb") as out:
        shutil.copyfileobj(response, out)
    require(digest(dest) == expected, "Unexpected installer SHA-256")


def registry(key, name=None, *, user=False):
    import winreg
    hive = winreg.HKEY_CURRENT_USER if user else winreg.HKEY_LOCAL_MACHINE
    try:
        with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return True if name is None else winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None


def fresh_env():
    import winreg
    # The Actions process inherited PATH before setup. Rebuild it from Windows,
    # without manually adding the app or inheriting any test command directory.
    machine = registry(r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "Path")
    user = registry("Environment", "Path", user=True) or ""
    env = os.environ.copy()
    env["PATH"] = winreg.ExpandEnvironmentStrings(machine + ";" + user)
    return env


def paths():
    return [os.path.normcase(os.path.normpath(p)) for p in fresh_env()["PATH"].split(";") if p]


def main():
    if (sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch"):
        raise SystemExit("Requires a disposable GitHub-hosted Windows runner")
    arch = {"X64": "x64", "ARM64": "arm64"}[os.environ["RUNNER_ARCH"]]
    target = {"arm64": "aarch64", "x64": "x86_64"}[arch] + "-pc-windows-msvc"
    require(target == os.environ["TARGET"], "Runner architecture mismatch")
    pair = os.environ["TEST_PAIR"].lower() == "true"
    names = ["pbpaste", "pbcopy"] if pair else ["pbpaste"]
    root = Path.cwd()
    source = root / "source"
    binary = source / "target" / target / "release/coreutils.exe"
    require(binary.is_file(), "Missing release binary")
    app = Path(os.environ["ProgramW6432"] if "ProgramW6432" in os.environ else os.environ["ProgramFiles"]) / "coreutils"
    require(not app.exists() and not registry(APP_KEY) and not registry(UNINSTALL),
            "Refusing to touch an existing Coreutils install")
    original_path = paths()
    shell = [shutil.which("pwsh.exe"), "-NoLogo", "-NonInteractive"]
    cmd = [os.environ["COMSPEC"], "/d", "/c"]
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
    version = RELEASE + ".1"  # Local installer stamp only. The Rust version stays unchanged.
    run("Inno compiler", [compiler / "ISCC.exe", "/Q", f"/DAppVersion={version}",
                          f"/DArchitecturesAllowed={platform}", f"/DSource={binary}",
                          f"/O{work}", "/Fcandidate", "coreutils.iss"], cwd=source, timeout=180)
    print("Verified unsigned installer built from coreutils.iss", flush=True)

    def install(setup, expected):
        run("Coreutils setup", [setup, *SILENT, "/TASKS=addtopath", f"/DIR={app}"], cwd=work)
        require(registry(UNINSTALL, "DisplayVersion") == expected, "Installed version mismatch")
        require(paths().count(os.path.normcase(str(app / "bin"))) == 1, "Expected exactly one PATH entry")

    def verify_install(stage):
        exe = app / "coreutils.exe"
        require(digest(exe) == digest(binary), "Installed executable differs from build")
        env = fresh_env()
        profile_body = profile_text()
        require(profile_body.count(marker) == 2, "Expected one current-user profile section")
        for name in names:
            link = app / "bin" / (name + ".exe")
            require(link.samefile(exe) and (app / "cmd" / (name + ".cmd")).samefile(exe),
                    "Installer did not generate both hard links")
            require(f"'{name}'" in profile_body, "Command missing from installed profile")
            first = run("CMD lookup", cmd + ["where.exe", name], env=env, cwd=work).splitlines()[0]
            require(Path(os.fsdecode(first)) == link, "CMD resolved a different binary")
            ps = f"if ((Get-Command {name}).Source -ne '{link}') {{ exit 9 }}; {name} --help; exit $LASTEXITCODE"
            for label, command in [("CMD", cmd + [name, "--help"]),
                                   ("PowerShell", shell + ["-Command", ps])]:
                help_text = run(label, command, env=env, cwd=work)
                require(b"UTF-8" in help_text and name.encode() in help_text, "Installed help mismatch")
        # Independent seed and readback, all child processes launched outside the build tree.
        forms = "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Clipboard]::"
        def clipboard(method):
            return run("Windows Forms", shell + ["-STA", "-Command", "$ErrorActionPreference='Stop'; " +
                       forms + method], cwd=work, env=env)
        try:
            clipboard('SetText("sample`r`nsample")')
            require(run("CMD paste", cmd + ["pbpaste"], env=env, cwd=work) == b"sample\nsample",
                    "Installed paste output mismatch")
            if pair:
                run("CMD pipeline", cmd + ["pbpaste | uniq | pbcopy"], env=env, cwd=work)
                require(clipboard("GetText()").strip() == b"sample", "CMD copy mismatch")
                run("PowerShell pipeline", shell + ["-Command", "pbpaste | pbcopy; exit $LASTEXITCODE"],
                    env=env, cwd=work)
                require(run("CMD readback", cmd + ["pbpaste"], env=env, cwd=work) == b"sample\n",
                        "Installed PowerShell round trip mismatch")
        finally:
            clipboard("Clear()")
        print(f"Verified {stage} links, PATH, profile, fresh CMD and PowerShell, clipboard", flush=True)

    def remove():
        uninstallers = list(app.glob("unins*.exe"))
        require(len(uninstallers) == 1, "Missing or ambiguous uninstaller")
        run("Coreutils uninstall", [uninstallers[0], *SILENT], cwd=work)
        for _ in range(60):
            if not app.exists() and not registry(UNINSTALL):
                break
            time.sleep(0.5)
        require(not app.exists() and not registry(APP_KEY) and not registry(UNINSTALL),
                "Coreutils files or registry keys remain")
        require(paths() == original_path, "PATH differs after uninstall")
        require(profile_text() == original_profile, "PowerShell profile differs after uninstall")
        print("Verified uninstall, PATH, registry and profile cleanup", flush=True)

    for upgrade in (False, True):
        try:
            if upgrade:
                install(old, RELEASE)
                utilities = run("baseline list", [app / "coreutils.exe", "--list"]).splitlines()
                require(all(n.encode() not in utilities for n in names), "Command already in baseline")
                print(f"Verified published baseline {RELEASE} lacks the proposed commands", flush=True)
            install(candidate, version)
            verify_install("upgrade" if upgrade else "clean install")
        finally:
            if app.exists() and registry(UNINSTALL):
                remove()


if __name__ == "__main__":
    main()
