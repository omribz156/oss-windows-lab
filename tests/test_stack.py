"""Exercise the release binary and the installed profile on the hosted runner."""
import os
from pathlib import Path
import sys

import test_manager
import test_pbcopy
import test_pbpaste
from test_compare_install import exercise
from test_installer import require
from test_sed_install import PROBE, scenarios
from test_shell import invoke
from test_text_pipeline import pe

# Make every simulated line come from the previous handler, including after reload.
READER = r"""
$script:__COREUTILS_PREV_READLINE__ = { $script:sample }
"""
RELOAD = r"""
. $PROFILE
$script:sample = "sed 's/old value/new value/g' 'two words.txt'"
$firstLine = PSConsoleHostReadLine
if (!$firstLine.Contains('sed.cmd')) { exit 21 }
$script:priorWrapper = $Function:PSConsoleHostReadLine
$script:hit = 0
$Function:PSConsoleHostReadLine = {
    if (++$script:hit -gt 1) { throw 'unexpected reader recursion' }
    $line = & $script:priorWrapper
    if ($line -cne $script:sample) { throw 'inner rewrite' }
    return $line
}
. $PROFILE
$reader = '[Microsoft.PowerShell.PSConsoleReadLine]::ReadLine($host.Runspace, $ExecutionContext, $lastRunStatus)'
$inner = $script:priorWrapper.ToString()
if (!$inner.Contains($reader)) { exit 22 }
$script:priorWrapper = [scriptblock]::Create($inner.Replace($reader, '$script:sample'))
if ((PSConsoleHostReadLine) -cne $firstLine -or $script:hit -ne 1) { exit 23 }
if ($script:__COREUTILS_READLINE_DEPTH__ -ne 0) { exit 24 }
"""


def main():
    require(sys.platform == "win32" and os.getenv("GITHUB_ACTIONS") == "true"
            and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch", "Hosted Windows only")
    machine = {"X64": 0x8664, "ARM64": 0xAA64}[os.environ["RUNNER_ARCH"]]
    source = Path("source").resolve()
    binary = source / "target" / os.environ["TARGET"] / "release/coreutils.exe"
    pe(binary, machine)
    invoke("Rewrite", "-Mode", "combined", "-Source", source / "src/pwsh-install-template.ps1",
           "-Exe", binary)
    test_pbpaste.main(binary)
    test_pbcopy.main(binary)
    exercise(("sed", "pbpaste", "pbcopy"), scenarios, READER + PROBE + RELOAD)
    print("Verified installed hook reload and reader chaining", flush=True)
    test_manager.PROBE = READER + test_manager.PROBE
    test_manager.main()


if __name__ == "__main__":
    main()
