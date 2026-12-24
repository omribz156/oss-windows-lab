"""Check how short synthetic commands write output under Windows nohup."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def verify_machine(binary, target):
    expected, runner = {
        "aarch64-pc-windows-msvc": (0xAA64, "ARM64"),
        "x86_64-pc-windows-msvc": (0x8664, "X64"),
    }[target]
    require(os.environ.get("RUNNER_ARCH") == runner, "Wrong runner architecture")
    with binary.open("rb") as exe:
        exe.seek(60)
        exe.seek(int.from_bytes(exe.read(4), "little"))
        require(exe.read(4) == b"PE\0\0", "Expected a PE binary")
        require(int.from_bytes(exe.read(2), "little") == expected, "Wrong binary architecture")


def contains(path, marker):
    try:
        return marker in path.read_bytes()
    except (FileNotFoundError, PermissionError):
        return False


def wait_for(path, marker):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if contains(path, marker):
            return True
        time.sleep(0.05)
    return False


def commands():
    return [
        ("cmd", [shutil.which("cmd.exe"), "/d", "/c", "echo", "cmd-marker"]),
        ("pwsh", [shutil.which("pwsh.exe"), "-NoLogo", "-NoProfile", "-NonInteractive",
                  "-Command", "Write-Output 'pwsh-marker'"]),
        ("python", [sys.executable, "-c",
                    "import sys; print('python-marker'); print('second-marker', file=sys.stderr)"]),
    ]


def redirected(exe):
    for name, command in commands():
        marker = (name + "-marker").encode()
        result = subprocess.run(command, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=15)
        require(result.returncode == 0 and marker in result.stdout, "Control failed")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with (root / "out").open("wb") as out, (root / "err").open("wb") as err:
                launch = subprocess.run([exe, *command], cwd=root, stdin=subprocess.DEVNULL,
                                        stdout=out, stderr=err, timeout=15)
            require(launch.returncode == 0, "Command launch failed")
            ok = wait_for(root / "out", marker)
            require(not (root / "nohup.out").exists(), "Unexpected output file")
            if name == "python":
                require(wait_for(root / "err", b"second-marker"), "Missing redirected stderr")
            print("REDIRECTED", name, "control=pass launch=0 output=" + str(ok), flush=True)
            if name != "pwsh":
                require(ok, "Missing redirected output")


def terminal(exe):
    # This helper runs in its own console. All data read here is synthetic.
    require(sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty(),
            "Expected a Windows console")
    for name, command in commands():
        target = Path(name)
        target.mkdir()
        output = target / "nohup.out"
        output.write_bytes(b"previous\n")
        launch = subprocess.run([exe, *command], cwd=target, timeout=15)
        require(launch.returncode == 0, "Console command launch failed")
        ok = wait_for(output, (name + "-marker").encode())
        require(output.read_bytes().startswith(b"previous\n"), "Lost earlier output")
        if name == "python":
            require(wait_for(output, b"second-marker"), "Console stderr missing")
        if name != "pwsh":
            require(ok, "Missing terminal output")
        (target / "result").write_text(str(ok), encoding="ascii")


def main(exe, target):
    verify_machine(exe, target)
    redirected(exe)
    with TemporaryDirectory() as folder:
        result = subprocess.run([sys.executable, Path(__file__).resolve(), "console", exe],
                                cwd=folder, creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=65)
        require(result.returncode == 0, "Terminal checks failed")
        for name, _ in commands():
            status = (Path(folder) / name / "result").read_text(encoding="ascii")
            require(status in ("True", "False"), "Missing terminal result")
            print("TERMINAL", name, "launch=0 output=" + status)

        # A missing program fails at launch. A child exit code is not returned.
        for args, expected in [(["absent-nohup-test-command.exe"], 127),
                               ([sys.executable, "-c", "raise SystemExit(7)"], 0)]:
            p = subprocess.run([exe, *args], cwd=folder, capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=15)
            require(p.returncode == expected, "Unexpected launcher status")
        print("STATUS missing=127 launched=0")


if __name__ == "__main__":
    if sys.argv[1] == "console":
        terminal(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]).resolve(), sys.argv[2])
