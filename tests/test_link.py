"""Exercise the documented MSVC name conflict with a disposable official install."""
import os
from pathlib import Path
import sys
import tempfile
import time

from test_installer import (APP_KEY, BASELINE, RELEASE, SILENT, UNINSTALL,
                            fetch, paths, registry, require, run)


def main():
    require(sys.platform == "win32" and os.getenv("GITHUB_ACTIONS") == "true"
            and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch = {"X64": "x64", "ARM64": "arm64"}[os.environ["RUNNER_ARCH"]]
    programs = Path(os.environ.get("ProgramW6432", os.environ["ProgramFiles"]))
    app = programs / "coreutils"
    require(not app.exists() and not registry(APP_KEY) and not registry(UNINSTALL),
            "Refusing to change an existing install")
    initial = paths()
    toolsets = programs / "Microsoft Visual Studio"
    linkers = sorted(toolsets.glob(f"*/*/VC/Tools/MSVC/*/bin/Host*/{arch}/link.exe"))
    require(linkers, "Missing Visual Studio linker")
    linker = next((p for p in linkers if p.parent.parent.name.lower() == "host" + arch), linkers[-1])
    where = Path(os.environ["SystemRoot"]) / "System32/where.exe"
    manager = app / "bin/coreutils-manager.exe"
    binary = app / "bin/link.exe"
    wrapper = app / "cmd/link.cmd"
    work = Path(tempfile.mkdtemp(dir=os.environ["RUNNER_TEMP"]))
    setup = work / "setup.exe"
    fetch(f"https://github.com/microsoft/coreutils/releases/download/v{RELEASE}/coreutils-{RELEASE}-{arch}.exe",
          setup, BASELINE[arch])

    def check(enabled):
        # Only this child process gets the test search order.
        env = dict(os.environ, PATH=os.pathsep.join([str(app / "bin"), str(linker.parent)]))
        hits = run("lookup", [where, "link.exe"], env=env, cwd=work).decode().splitlines()
        expected = [binary, linker] if enabled else [linker]
        require(list(map(Path, hits)) == expected, "Wrong search order")
        require(binary.is_file() == wrapper.is_file() == enabled, "Wrong link state")
        require(run("cat", [app / "bin/cat.exe"], data=b"ok\n", cwd=work) == b"ok\n",
                "Unrelated utility changed")

    try:
        run("install", [setup, *SILENT, "/TASKS=addtopath", f"/DIR={app}"], cwd=work)
        require(registry(UNINSTALL, "DisplayVersion") == RELEASE, "Unexpected version")
        check(True)
        run("disable", [manager, "disable", "link"], cwd=work)
        check(False)
        (work / "sample.c").write_text("int add(int a, int b) { return a + b; }", encoding="ascii")
        run("MSVC compile", [linker.with_name("cl.exe"), "/nologo", "/c", "sample.c"], cwd=work)
        run("MSVC library", [linker, "/lib", "/out:sample.lib", "sample.obj"], cwd=work)
        require((work / "sample.lib").stat().st_size > 0, "Missing library")
        (work / "original").write_bytes(b"ok")
        run("multicall", [app / "coreutils.exe", "link", "original", "copy"], cwd=work)
        require((work / "original").samefile(work / "copy"), "Multicall did not create a link")
        run("enable", [manager, "enable", "link"], cwd=work)
        check(True)
        print(f"Verified {arch} MSVC lookup, disable, cat, multicall and enable", flush=True)
    finally:
        if app.exists() and registry(UNINSTALL):
            uninstallers = list(app.glob("unins*.exe"))
            require(len(uninstallers) == 1, "Missing or ambiguous uninstaller")
            run("uninstall", [uninstallers[0], *SILENT], cwd=work)
            for _ in range(60):
                if not app.exists() and not registry(UNINSTALL):
                    break
                time.sleep(0.5)
            require(not app.exists() and not registry(APP_KEY) and not registry(UNINSTALL)
                    and paths() == initial, "Unexpected state after cleanup")
            print("Verified package, registry and PATH cleanup", flush=True)


if __name__ == "__main__":
    main()
