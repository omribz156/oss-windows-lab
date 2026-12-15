param(
    [Parameter(Mandatory)][string]$Source,
    [switch]$Before
)
# Exercise only two functions from the installer. Never run its profile discovery or registry updates.
$ErrorActionPreference = 'Stop'
$sourceFile = (Resolve-Path $Source).Path
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($sourceFile, [ref]$null, [ref]$parseErrors)
if ($parseErrors) { throw 'Installer parse failed' }
foreach ($name in @('Update-PowerShellProfile', 'Remove-FileIfExists')) {
    $fn = $ast.Find({param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name}, $false)
    . ([scriptblock]::Create($fn.Extent.Text))
}
if (!$IsWindows) {
    function Get-AuthenticodeSignature { param($LiteralPath) }
}
$SectionMarker = 'lab-managed-section'
$mark = "# $SectionMarker"
$section = "$mark`r`n# example`r`n$mark"
$root = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))).FullName
try {
    $file = Join-Path $root 'profile.ps1'
    $changed = 0
    $cases = 0
    foreach ($encoding in @([Text.UTF8Encoding]::new($false), [Text.UTF8Encoding]::new($true), [Text.Encoding]::Unicode)) {
        foreach ($text in @("`n# user settings`n# Ω`n`n", '# keep final byte', '')) {
            foreach ($refresh in @($false, $true)) {
                [IO.File]::WriteAllText($file, $text, $encoding)
                [IO.File]::SetLastWriteTimeUtc($file, [datetime]'2021-01-02T00:00:00Z')
                $stamp = [IO.File]::GetLastWriteTimeUtc($file)
                $bytes = [Convert]::ToBase64String([IO.File]::ReadAllBytes($file))
                $null = Update-PowerShellProfile $file $refresh $false $section $refresh
                if (![IO.File]::Exists($file) -or [IO.File]::GetLastWriteTimeUtc($file) -ne $stamp -or
                    [Convert]::ToBase64String([IO.File]::ReadAllBytes($file)) -cne $bytes) {
                    if ($refresh) { throw 'Unexpected refresh write' }
                    $changed++
                }
                $cases++
            }
        }
    }
    if (($changed -gt 0) -ne [bool]$Before) { throw 'Unexpected unmarked profile behavior' }
    Write-Output "Verified profile checks=$cases changed=$changed"
    [IO.File]::WriteAllText($file, '# user settings')
    $null = Update-PowerShellProfile $file $true $false $section $false
    $null = Update-PowerShellProfile $file $true $false $section.Replace('example', 'updated') $true
    $body = [IO.File]::ReadAllText($file)
    if (!$body.Contains('updated') -or $body.Contains('example') -or ([regex]::Matches($body, $SectionMarker)).Count -ne 2) {
        throw 'Incorrect managed refresh'
    }
    $null = Update-PowerShellProfile $file $false $false '' $false
    if ([IO.File]::ReadAllText($file).Trim() -cne '# user settings') { throw 'Unexpected removal result' }
    [IO.File]::WriteAllText($file, $mark)
    $rejected = $false
    try { $null = Update-PowerShellProfile $file $false $false '' $false } catch { $rejected = $_.Exception.Message.StartsWith('Invalid coreutils section markers') }
    if (!$rejected -or [IO.File]::ReadAllText($file) -cne $mark) { throw 'Incomplete marker checks failed' }
    [IO.File]::WriteAllText($file, $section)
    $null = Update-PowerShellProfile $file $false $false '' $false
    if (Test-Path -LiteralPath $file) { throw 'Section-only profile was not removed' }
    Write-Output 'Verified managed install, refresh, cleanup and invalid markers'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force
}
