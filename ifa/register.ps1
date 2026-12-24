$ErrorActionPreference='Stop'
if($PSVersionTable.PSVersion -lt [version]'7.5'){throw '需要 PowerShell 7.5 或更新版本'}
. "$PSScriptRoot/api.ps1"
. "$PSScriptRoot/hmi.ps1"
$null=Get-ViewTools
$exe=(Get-Process -Id $PID).Path
$server=(Resolve-Path "$PSScriptRoot/server.ps1").Path
codex mcp add ifa-evolution-local -- $exe -NoProfile -NonInteractive -File $server
if($LASTEXITCODE){throw 'Codex 注册失败'}
codex mcp get ifa-evolution-local
