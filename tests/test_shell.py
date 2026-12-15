"""Probe pinned Coreutils PowerShell functions on synthetic files only."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from test_mktemp import ARCH, microsoft, require
from test_text_pipeline import pe

BASE = "9233b38b2f52ef579732f3b732aa46ce6710e516"


def invoke(test, *args):
    process = subprocess.run(["pwsh.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
                              "-File", f"tests/Test-{test}.ps1", *args],
                             capture_output=True, timeout=90)
    for line in process.stdout.decode(errors="replace").splitlines():
        if re.fullmatch(r"Verified (profile checks=\d+ changed=\d+|managed install, refresh, cleanup and invalid markers|(calls|nested|arrays|before|combined) probes=\d+ executed=\d+ original failures=\d+)", line):
            print(line, flush=True)
    if process.returncode:
        problem = re.search(rb"(?:Parse failure|Wrong output) in (calls|nested|arrays|before|combined) case (\d+)",
                            process.stderr)
        if problem:
            raise RuntimeError(problem.group().decode("ascii"))
        raise RuntimeError(f"{test} failed with exit {process.returncode}")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args]).strip()


def main():
    require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    arch, machine, digest = ARCH[os.environ["RUNNER_ARCH"]]
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        exe = microsoft(root, arch, digest)
        pe(exe, machine)
        print(f"Verified release SHA256 and PE type for {arch}", flush=True)
        for mode in ("before", "profiles", "calls", "nested", "arrays", "combined"):
            candidate = root / mode
            subprocess.check_call(["git", "-c", "advice.detachedHead=false", "clone", "--quiet", "--no-hardlinks", "--config", "core.autocrlf=false", "source", candidate])
            require(git(candidate, "rev-parse", "HEAD") == BASE.encode(), "Wrong Microsoft source")
            patches = {"before": [], "combined": ["manager", "profiles", "calls", "nested", "arrays"]}.get(mode, [mode])
            for patch in patches:
                path = Path(f"patches/{patch}.patch")
                local = root / (patch + ".patch")
                local.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
                git(candidate, "apply", "--check", local)
                git(candidate, "apply", local)
            git(candidate, "diff", "--check")
            if mode in ("before", "profiles", "combined"):
                invoke("Profile", candidate / "src/pwsh-install.ps1", *(["-Before"] if mode == "before" else []))
            if mode != "profiles":
                invoke("Rewrite", candidate / "src/pwsh-install-template.ps1", mode, "-Exe", exe)


if __name__ == "__main__":
    main()
