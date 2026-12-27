$ErrorActionPreference = 'Stop'
$dll = if($env:KV_DLL){$env:KV_DLL}else{Join-Path $PSScriptRoot '../src/bin/Release/net10.0-windows/KeyenceKv.dll'}
$asm = [Reflection.Assembly]::LoadFrom((Resolve-Path $dll))
$type = $asm.GetType('Mnemonic')
$verify = $type.GetMethod("Verify")
$node = $asm.GetType('EditorProbe+Node')
$rows = [Activator]::CreateInstance($verify.GetParameters()[1].ParameterType)
function Add-TestNode([int]$number,$parent,[string]$label) {
    $rows.Add($node.GetConstructors()[0].Invoke([object[]]@($number,$parent,0,$label)))
}
function Confirm-Case($ok,[string]$label) {
    if(!$ok){throw "unexpected result $label"}
    Write-Output "PASS $label"
}
$folder = [IO.Directory]::CreateTempSubdirectory('kv021-fixture-').FullName
$file = Join-Path $folder 'Axis.mnm'
function Set-TestModule([string]$name,[int]$kind,[string]$body) {
    $text = "DEVICE:60`r`n;MODULE:$name`r`n;MODULE_TYPE:$kind`r`n$body"
    [IO.File]::WriteAllText($file,$text,[Text.Encoding]::Unicode)
}
function Get-TestIndex { return $verify.Invoke($null,[object[]]@($folder,$rows)) }
try {
    Add-TestNode 1 $null '程序(显示执行顺序): Demo'
    Add-TestNode 2 1 'Axis [2]'
    Add-TestNode 3 2 '局部变量'
    Set-TestModule 'Axis' 0 'LD Test'
    $matched=Get-TestIndex
    $entry=$matched.Files[0]
    Confirm-Case ($entry.NodeId -eq 2 -and $entry.BodyLines -eq 1 -and $matched.Status -eq 'matched') 'exact match'
    Set-TestModule 'Axis' 0 ''
    $rejected=$false
    try { $null=$type.GetMethod("Read").Invoke($null,[object[]]@($folder,$entry,0,1)) }
    catch { $rejected=$_.Exception.GetBaseException().Message.Contains('已变化') }
    Confirm-Case $rejected 'changed file rejected'
    Confirm-Case ((Get-TestIndex).Files[0].BodyLines -eq 0) 'header only'
    Set-TestModule 'Axis' 2 ''
    Confirm-Case ((Get-TestIndex).Files[0].Match -eq 'unmatched') 'wrong module type'
    Set-TestModule 'Other' 0 ''
    Confirm-Case ((Get-TestIndex).Files[0].Match -eq 'name_mismatch') 'name mismatch'
    Add-TestNode 4 1 'AXIS [3]'
    Add-TestNode 5 4 '书签'
    Set-TestModule 'Axis' 0 ''
    Confirm-Case ((Get-TestIndex).Files[0].Match -eq 'ambiguous') 'ambiguous'
    [IO.File]::WriteAllText($file,'invalid')
    $bad=$false
    try { $null=Get-TestIndex } catch { $bad=$_.Exception.GetBaseException().Message.Contains('UTF-16LE') }
    Confirm-Case $bad 'encoding rejected'
} finally {
    [IO.File]::Delete($file)
    [IO.Directory]::Delete($folder)
}
