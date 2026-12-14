# Run with PowerShell 7 against a full path to the multi-call binary.
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$Binary,
    [switch]$Interactive
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$exe = (Resolve-Path -LiteralPath $Binary).ProviderPath
$commands = @(& $exe --list)
if ($LASTEXITCODE -ne 0 -or @($commands -ceq 'tty').Count -ne 1) {
    throw 'Expected exactly one tty command'
}
$help = & $exe tty --help
if ($LASTEXITCODE -ne 0 -or ($help -join ' ') -notmatch '--silent') {
    throw 'tty help is missing --silent'
}
$normal = @('x' | & $exe tty 2>&1)
if ($LASTEXITCODE -ne 1 -or $normal.Count -ne 1 -or $normal[0] -cne 'not a tty') {
    throw "Unexpected piped response ($LASTEXITCODE) $normal"
}
foreach ($flag in '-s', '--silent', '--quiet') {
    $output = @('x' | & $exe tty $flag 2>&1)
    if ($LASTEXITCODE -ne 1 -or $output.Count) {
        throw "Piped tty $flag should return 1 silently"
    }
}
Write-Output "Dispatch, English help and piped stdin passed for $exe"
if ($Interactive) {
    if ([Console]::IsInputRedirected) { throw 'Use a real interactive console for this check' }
    $name = @(& $exe tty)
    if ($LASTEXITCODE -ne 0 -or $name.Count -ne 1 -or [string]::IsNullOrWhiteSpace($name[0])) {
        throw 'Expected a terminal name with status 0'
    }
    $silent = @(& $exe tty -s 2>&1)
    if ($LASTEXITCODE -ne 0 -or $silent.Count) { throw 'Interactive tty -s should return 0 silently' }
    Write-Output "Terminal and silent mode passed for $name"
}
