[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$From, [string]$PythonExe='')
$ErrorActionPreference = 'Stop'
$old = (Resolve-Path -LiteralPath $From).ProviderPath
if ($old -eq $PSScriptRoot -or (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'profiles'))) { throw 'Use a fresh package directory.' }
if (!(Test-Path -LiteralPath (Join-Path $old 'server.py'))) { throw 'Missing previous GT installation.' }
$profiles = Join-Path $old 'profiles'
$modes = @{}
if (Test-Path -LiteralPath $profiles) {
    foreach ($f in Get-ChildItem -LiteralPath $profiles -File) {
        if ($f.Name -match '^client-([a-zA-Z0-9_-]{1,48})\.json$') {
            $client = $Matches[1]
            $setting = (Get-Content -LiteralPath $f.FullName -Raw -Encoding UTF8 | ConvertFrom-Json).profile
            if ($setting -notin 'auto','lite','standard','full') { throw "Invalid profile $client" }
            $modes[$client] = $setting
        }
    }
}
if (!$modes.Count) { $modes['default']='Full' }
& (Join-Path $PSScriptRoot 'Install.ps1') -PythonExe $PythonExe
foreach ($client in ($modes.Keys | Sort-Object)) {
    & (Join-Path $PSScriptRoot 'Configure.ps1') -Client $client -Mode $modes[$client]
}
Write-Output 'Upgrade ready. Switch your client entry to this folder. Keep the old entry for rollback.'
