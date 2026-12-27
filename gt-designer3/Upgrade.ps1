[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$From, [string]$PythonExe='',
      [string]$InspectConfig='', [string]$Client='default')
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'Install.ps1') -PythonExe $PythonExe -Client $Client -From $From -InspectConfig $InspectConfig
