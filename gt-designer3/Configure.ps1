[CmdletBinding()]
param(
    [ValidatePattern('^[a-zA-Z0-9_-]{1,48}$')][string]$Client = 'default',
    [ValidateSet('Auto','Lite','Standard','Full')][string]$Mode = 'Auto'
)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $python -B -X utf8 (Join-Path $PSScriptRoot 'configure_gt.py') "--client=$Client" "--profile=$Mode"
if ($LASTEXITCODE -ne 0) { throw 'GT configuration failed.' }
