[CmdletBinding(SupportsShouldProcess)]
param()
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $PSScriptRoot -Force).FullName
$target = Join-Path $root '.venv'
if (!(Test-Path -LiteralPath $target)) { Write-Output 'Already uninstalled.'; return }
foreach ($path in @($root,$target)) {
    $node = Get-Item -LiteralPath $path -Force
    if (!$node.PSIsContainer -or $node.FullName -ne $path -or ($node.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unexpected directory or link.' }
}
$marker = Join-Path $target 'gt-kit-owner.txt'
if (!(Test-Path -LiteralPath $marker -PathType Leaf) -or (Get-Content -LiteralPath $marker -Raw -Encoding UTF8) -ne $root) { throw 'Unmanaged environment. Nothing removed.' }
$active = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith(($target+'\'),[StringComparison]::OrdinalIgnoreCase) -or
        ($_.CommandLine -and $_.CommandLine.IndexOf((Join-Path $root 'server.py'),[StringComparison]::OrdinalIgnoreCase) -ge 0) }
if ($active) { throw 'Disconnect this MCP server before uninstalling.' }
$items = Get-ChildItem -LiteralPath $target -Force -Recurse
foreach ($item in $items) {
    if (!$item.FullName.StartsWith(($target+'\'),[StringComparison]::OrdinalIgnoreCase) -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.Extension -match '^\.(gtw|gtx|gty|gt3|gt32|gtxs|gtys|gtyp|gte)$') {
        throw 'Unexpected file or link. Nothing removed.'
    }
}
if ($PSCmdlet.ShouldProcess($target, 'Recycle managed Python environment')) {
    Add-Type -AssemblyName Microsoft.VisualBasic
    [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($target, [Microsoft.VisualBasic.FileIO.UIOption]::OnlyErrorDialogs, [Microsoft.VisualBasic.FileIO.RecycleOption]::SendToRecycleBin, [Microsoft.VisualBasic.FileIO.UICancelOption]::ThrowException)
    Write-Output 'Runtime removed. Profiles, sources and project results retained. Remove the corresponding entry from your client.'
}
