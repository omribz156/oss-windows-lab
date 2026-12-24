param(
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][ValidateSet('before','calls','nested','arrays','combined')][string]$Mode,
    [string]$Exe
)
$ErrorActionPreference = 'Stop'
if ($IsWindows -and ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:GITHUB_EVENT_NAME -ne 'workflow_dispatch')) {
    throw 'Hosted Windows only'
}
$sourceText = Get-Content -LiteralPath $Source -Raw
$parent = if ($IsWindows) { Split-Path -Parent $Exe } else { [IO.Path]::GetTempPath() }
$root = (New-Item -ItemType Directory -Path (Join-Path $parent ('Test space ' + [guid]::NewGuid()))).FullName
$tools = @('echo','basename','dirname','ls','cat','printf','sort')
$cmdDir = $root + [IO.Path]::DirectorySeparatorChar
$names = ($tools | ForEach-Object { "'$_'" }) -join ','
if ($Mode -eq 'combined') {
    $names = $names.Replace("'sort'", "'sort.exe','sort.cmd'")
}
$body = $sourceText.Replace("'!!COREUTILS!!'", $names).Replace('!!CMDDIR!!', $cmdDir.Replace("'", "''"))
$reader = '[Microsoft.PowerShell.PSConsoleReadLine]::ReadLine($host.Runspace, $ExecutionContext, $lastRunStatus)'
if (!$body.Contains($reader)) { throw 'Unexpected reader' }
$body = $body.Replace($reader, '$script:sample')
function PSConsoleHostReadLine { $script:sample }
. ([scriptblock]::Create($body))
$checks = 0
$failedBefore = 0
$ran = 0
$paths = @('one file.txt', 'two file.txt')
$singleton = @('one file.txt')
$values = @('one two', '*', 'three')
$cases = @(
    @('plain', 'echo ok', 'ok'),
    @('plain', 'echo first; echo second', "first`nsecond"),
    @('plain', 'echo "two words"', 'two words'),
    @('plain', 'echo "one two" | cat', 'one two'),
    @('calls', '& echo ok', 'ok'),
    @('calls', '& "echo.exe" "one two"', 'one two'),
    @('calls', "& 'echo.cmd' three", 'three'),
    @('calls', '. echo ok', 'ok'),
    @('calls', 'echo text | & cat', 'text'),
    @('calls', '& echo one; & echo two', "one`ntwo"),
    @('nested', 'echo (echo here)', 'here'),
    @('nested', 'echo $(echo sub)', 'sub'),
    @('nested', 'echo "$(echo quoted)"', 'quoted'),
    @('nested', 'echo (echo left) (echo right) end', 'left right end'),
    @('nested', 'echo (echo (echo deep))', 'deep'),
    @('nested', 'basename (dirname "top/child/file.txt")', 'child'),
    @('nested', 'echo (echo one | cat) | cat', 'one'),
    @('nested', 'echo $(echo "two words") tail', 'two words tail'),
    @('nested', 'echo (echo abc); echo (echo def)', "abc`ndef"),
    @('nested', 'echo "X$(echo ok)Y" (echo z)', 'XokY z'),
    @('arrays', 'cat $paths', "first`nsecond"),
    @('arrays', 'cat $singleton', 'first'),
    @('arrays', 'cat "$paths"', 'joined'),
    @('arrays', 'printf "[%s]\n" $values', "[one two]`n[*]`n[three]"),
    @('arrays', 'printf "[%s]\n" "$values"', '[one two * three]'),
    @('combined', 'cat $(echo "one file.txt"; echo "two file.txt")', "first`nsecond"),
    @('combined', '& echo (& echo inner)', 'inner'),
    @('combined', 'echo $(echo first | & cat) | & cat', 'first'),
    @('combined', '& sort.exe -n data.txt', "2`n9`n11")
)
Push-Location -LiteralPath $root
try {
    if ($IsWindows) {
        foreach ($name in $tools) {
            $null = New-Item -ItemType HardLink -Path "$root/$name.cmd" -Target $Exe
        }
        [IO.File]::WriteAllText("$root/one file.txt", "first`n")
        [IO.File]::WriteAllText("$root/two file.txt", "second`n")
        [IO.File]::WriteAllText("$root/one file.txt two file.txt", "joined`n")
        [IO.File]::WriteAllText("$root/data.txt", "9`n11`n2`n")
    }
    foreach ($case in $cases) {
        $group, $script:sample, $expected = $case
        if ($Mode -ne 'combined' -and $group -ne 'plain' -and $group -ne $Mode -and
            ($Mode -ne 'before' -or $group -eq 'combined')) { continue }
        $checks++
        $bad = $false
        try {
            $line = PSConsoleHostReadLine
            $errors = $null
            $null = [System.Management.Automation.Language.Parser]::ParseInput($line, [ref]$null, [ref]$errors)
            $bad = ($errors.Count -gt 0) -or !$line.Contains($root)
        } catch { $bad = $true }
        if ($Mode -eq 'before' -and $group -eq 'arrays') {
            if ($script:sample -cne 'cat $paths') { continue }
            $expected = 'joined'
        }
        elseif ($Mode -eq 'before' -and $group -ne 'plain') {
            if ($bad) { $failedBefore++ }
            continue
        }
        if ($bad) { throw "Parse failure in $Mode case $checks" }
        if ($IsWindows) {
            $actual = & ([scriptblock]::Create($line))
            if ($LASTEXITCODE -ne 0 -or ($actual -join "`n") -cne $expected) {
                throw "Wrong output in $Mode case $checks"
            }
            $ran++
        }
    }
    if ($Mode -in @('arrays', 'combined')) {
        if (@(__coreutils_q @()).Count -ne 0 -or (__coreutils_q $null) -cne '""' -or
            (@(__coreutils_q $paths) -join '|') -cne '"one file.txt"|"two file.txt"' -or
            (@(__coreutils_q @('a"b', 'c\')) -join '|') -cne '"a\"b"|"c\\"') {
            throw 'Quoting controls failed'
        }
    }
    if ($Mode -eq 'before' -and $failedBefore -lt 10) { throw 'Recheck original failures' }
    foreach ($script:sample in @('Get-Date', 'Get-ChildItem | Sort-Object Name', '& $tool arg', 'Write-Output "echo"')) {
        if ((PSConsoleHostReadLine) -cne $script:sample) { throw 'Unexpected rewrite' }
    }
    if ($Mode -eq 'combined') {
        $script:sample = '9, 2, 11 | sort'
        if ((PSConsoleHostReadLine) -cne $script:sample) { throw 'Bare alias changed' }
    }
    Write-Output "Verified $Mode probes=$checks executed=$ran original failures=$failedBefore"
} finally {
    Pop-Location
    Remove-Item -LiteralPath $root -Recurse -Force
}
