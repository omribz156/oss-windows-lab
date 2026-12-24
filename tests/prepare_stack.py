"""Recreate the reviewed Windows integration build using public revisions only."""
from pathlib import Path
import subprocess
import tempfile

BASE = "9233b38b2f52ef579732f3b732aa46ce6710e516"
MAIN = "b8c356bd596d93b49f1fa2f839982a151293f02d"
CHANGES = (
    (214, "25652714dd8bc4d7b4dbafff9d0978c85d9d679c"),
    (207, "2902090a335fc3c31c60bbf3d971dfe89410a912"),
    (208, "9a703036e2087f325b686811cd19444583153b44"),
    (210, "91c9dd75b539805b660a2576e4eb68064433d0eb"),
    (212, "7c90666509e7b391ff0004b1052ed4475c1046e3"),
    (213, "eb2cd7750a93cb502e7af09d73e313275af28e30"),
    (206, "473f35e75873d8be5e1a8b018db550386c8a90b8"),
)
EXPECTED = {
    "Cargo.lock": "c611ab964be89b5dd9a3af1146afe52409068535",
    "Cargo.toml": "92a08f882f2f405e8082726f3109978fa5bcd2b3",
    "build.rs": "4dcd1ed2fffa742edcae4445ca7e5966c31e5ea4",
    "src/clipboard.rs": "4d9bebfbfcd9134074c90d0c4ce0a86ee138eeb2",
    "src/main.rs": "812119acf2b6202199fc5ce41b9d8ea48702507f",
    "src/manager.rs": "b1c0d6fb70cb8a80aafa9d4d5236030a64a14097",
    "src/pbcopy.rs": "677261ff597cca8b075b4587dbb3814c52bb0729",
    "src/pbpaste.rs": "f16173dff6fb32f7fa77f64b96a420963dfe85c2",
    "src/pwsh-install-template.ps1": "a55b7ced2ce582eb337855e046a22dfcb3d88b7b",
    "src/pwsh-install.ps1": "43b86414151e09a0f954cba399c3b69c2d1fa8ef",
}


def prepare(source):
    def git(*args):
        return subprocess.check_output(["git", "-C", source, *args])

    if git("rev-parse", "HEAD").decode().strip() != MAIN:
        raise RuntimeError("Unexpected starting point")
    with tempfile.TemporaryDirectory() as scratch:
        patch = Path(scratch, "changes.patch")
        for number, revision in CHANGES:
            git("fetch", "--no-tags", "--depth=1", "origin", f"refs/pull/{number}/head")
            if git("rev-parse", "FETCH_HEAD").decode().strip() != revision:
                raise RuntimeError(f"Recheck PR {number} before testing")
            base = MAIN if number == 214 else BASE
            patch.write_bytes(git("diff", "--full-index", base, revision, "--",
                                  "src/", "Cargo.toml", "build.rs"))
            git("apply", "--index", "--3way", patch)
        patch.write_bytes(Path("patches/sed-submodule.patch").read_bytes().replace(b"\r\n", b"\n"))
        # The workflow already checked out sed. Apply just the build changes.
        build = ("--include=Cargo.toml", "--include=Cargo.lock", "--include=build.rs")
        git("apply", "--check", "--index", *build, patch)
        git("apply", "--index", *build, patch)
    git("diff", "--cached", "--check")
    changed = git("diff", "--cached", "--name-only").decode().splitlines()
    actual = {path: git("rev-parse", ":" + path).decode().strip() for path in changed}
    if actual != EXPECTED:
        raise RuntimeError("Unexpected combined source files")
    print("Verified every combined source file")


if __name__ == "__main__":
    prepare(Path("source"))
