[CmdletBinding()]
param([string]$PythonExe = '', [string]$From = '', [string]$InspectConfig = '',
    [ValidatePattern('^[a-zA-Z0-9_-]{1,48}$')][string]$Client = 'default',
    [ValidateSet('Auto','Lite','Standard','Full')][string]$Mode)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows x64 is required.' }
$root = $PSScriptRoot
$probe = "import sys,sysconfig; raise SystemExit(0 if sys.implementation.name=='cpython' and sys.version_info[:2]==(3,12) and sysconfig.get_platform()=='win-amd64' else 1)"
function Test-GtKitInterpreter {
    param([string]$FullPath)
    if (-not (Test-Path -LiteralPath $FullPath -PathType Leaf)) { return $false }
    & $FullPath -I -B -c $probe 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}
if ($PythonExe) {
    $PythonExe=(Resolve-Path -LiteralPath $PythonExe).ProviderPath
    if (-not (Test-GtKitInterpreter $PythonExe)) { throw 'Use -PythonExe with a CPython 3.12 x64 executable.' }
} else {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Python\pythoncore-3.12-64\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        "$env:SystemDrive\Python312\python.exe"
    )
    $launcher = Get-Command -Name py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($launcher -and $launcher.Source -notlike '*\WindowsApps\*') {
        $installed = @(& $launcher.Source -0p 2>$null)
        foreach ($line in $installed) {
            if ($line -match '3\.12.*?([A-Za-z]:\\.*?python\.exe)\s*$') { $candidates += $Matches[1] }
        }
    }
    foreach ($item in @(Get-Command -Name python.exe -All -CommandType Application -ErrorAction SilentlyContinue)) {
        if ($item.Source -notlike '*\WindowsApps\*') { $candidates += $item.Source }
    }
    $candidates += "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
    foreach ($candidate in $candidates) {
        if (Test-GtKitInterpreter $candidate) { $PythonExe=$candidate; break }
    }
}
if (-not $PythonExe) { throw 'CPython 3.12 x64 was not found. Install Python 3.12 x64 with venv and pip, or pass -PythonExe C:\Path\python.exe.' }
Write-Output "Using $PythonExe"
$options = @("--client=$Client")
if ($Mode) { $options += "--profile=$Mode" }
if ($From) { $options += "--from=$((Resolve-Path -LiteralPath $From).ProviderPath)" }
if ($InspectConfig) { $options += "--inspect-config=$((Resolve-Path -LiteralPath $InspectConfig).ProviderPath)" }
& $PythonExe -I -B -X utf8 (Join-Path $root 'bootstrap.py') @options
if ($LASTEXITCODE -ne 0) { throw "Installation or self-test failed (exit $LASTEXITCODE). See README.md." }
