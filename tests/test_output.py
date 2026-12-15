"""Exercise the upstream binary on generated data only."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from test_mktemp import require

require(sys.platform == "win32" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
        and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
before, after = (Path(name).resolve(strict=True) for name in sys.argv[1:])
with tempfile.TemporaryDirectory() as tmp:
    f = Path(tmp) / "bytes"
    f.write_bytes(bytes(range(256)) + b"x" * 96 + b"end")
    for fmt in ("", "-C", "-b", "-X", "-c", "-d", "-o", "-x", "-x -C -b"):
        results = []
        for binary, code in [(before, 101), (after, 1)]:
            cmd = [binary, *fmt.split(), f]
            results.append(subprocess.check_output(cmd, timeout=10))
            r, w = os.pipe()
            os.close(r)
            with os.fdopen(w, "wb") as dst:
                proc = subprocess.run(cmd, stdout=dst, stderr=subprocess.PIPE, timeout=10)
            require(proc.returncode == code and proc.stderr and
                    (b"panicked" in proc.stderr) == (code == 101), f"Write result {proc.returncode}, expected {code}")
        require(results[0] == results[1] and results[0], "Different output")
print("Verified nine output formats or combinations and closed pipe statuses 101 to 1")
