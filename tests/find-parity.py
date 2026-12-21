"""Compare standalone, renamed, and subcommand dispatch with synthetic fixtures."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def check(multi, old, base):
    suffix = multi.suffix
    work = base / "work"
    tree = work / "files"
    tree.mkdir(parents=True)
    for name in ("δ α.txt", "a b.txt", "z.rs", "résumé.md"):
        (tree / name).write_bytes(b"contents")
    names = ("find", "locate", "updatedb", "xargs")
    for cmd in names:
        path = base / (cmd + suffix)
        shutil.copyfile(multi, path)
        path.chmod(0o755)

    count = 0

    def compare(cmd, args, data=b"", code=0):
        nonlocal count
        outputs = []
        for entry in ([old / (cmd + suffix)], [multi, cmd], [base / (cmd + suffix)]):
            p = subprocess.run(
                [*entry, *args], input=data, capture_output=True, cwd=work, timeout=15,
                env=dict(os.environ, NO_COLOR="1", UUTILS_DIAG="never"),
            )
            outputs.append((p.returncode, p.stdout, p.stderr))
        count += 1
        if outputs[0][0] != code or not all(o == outputs[0] for o in outputs):
            raise ValueError(f"{cmd} case {count} failed, statuses {[o[0] for o in outputs]}")
        return outputs[0][1]

    for cmd in names:
        for flag in ("--version", "--help"):
            compare(cmd, [flag])
    raw = compare("find", ["files", "-type", "f", "-print0"])
    paths = {Path(x.decode()) for x in raw[:-1].split(b"\0")}
    if not raw.endswith(b"\0") or paths != {x.relative_to(work) for x in tree.iterdir()}:
        raise ValueError("Unexpected file names")
    if compare("xargs", ["-0", "-n", "1"], raw).splitlines() != raw[:-1].split(b"\0"):
        raise ValueError("Unexpected NUL pipeline result")
    compare("find", ["files", "-name", "*.txt", "-print0"])
    compare("find", ["absent"], code=1)
    compare("find", ["files", "-invalid-option"], code=1)
    compare("find", ["files", "-maxdepth", "0", "-printf", "%p"])
    compare("xargs", ["-n", "2"], b"one 'two words' three\n")
    compare("xargs", ["-r"], b"")
    compare("xargs", [], b"'not closed", code=1)
    compare("updatedb", ["--localpaths=" + str(tree), "--output=test.db"])
    if b"a b.txt" not in compare("locate", ["a b.txt", "--database=test.db"]):
        raise ValueError("Missing database entry")
    compare("locate", ["definitelyabsent", "--database=test.db"], code=1)
    if os.name == "posix":
        for cmd in names:
            compare(cmd, [b"\xff"], code=1)
    print(f"Identical exit status, stdout and stderr across three entry points for {count} cases")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        try:
            check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp).resolve())
        except ValueError as error:
            raise SystemExit(str(error)) from None
        except (OSError, subprocess.SubprocessError) as error:
            raise SystemExit(type(error).__name__) from None
