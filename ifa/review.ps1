param([Parameter(Mandatory)][guid]$DraftId,[switch]$Apply)
$ErrorActionPreference='Stop'
. "$PSScriptRoot/api.ps1"
$dir="$PSScriptRoot/drafts/$DraftId"
$meta=Get-Content -LiteralPath "$dir/metadata.json" -Raw | ConvertFrom-Json -AsHashtable -DateKind String
function Test-CurrentSource {
 $project=Get-ProjectInfo
 if(!$project.path -or $project.path -ne $meta.path){throw '当前工程路径不匹配'}
 $src=Read-IfaNode @{deviceId=$meta.deviceId} $meta.nodeId
 if((Get-Fingerprint $src) -ne $meta.hash){throw '原节点或工程已变化，请重新生成修改稿'}
 if($src.data.language -ne 'ST' -or $src.reader -notin 'GetSTFunctionBlock','GetSTFunction','GetSTProgram'){throw '不支持的节点'}
 $src
}
$source=Test-CurrentSource
$text=[IO.File]::ReadAllText("$dir/proposed.st")
if(!$text.Trim()){throw '正文为空'}
$method=$source.reader -replace '^Get','Update'
$field=$methods[$method].InputType.Fields.InDeclarationOrder()[2]
if($field.MessageType.FullName -ne $methods[$source.reader].OutputType.FindFieldByName('data').MessageType.FullName){throw 'API 版本不兼容'}
$source.data.body=$text
$payload=ConvertTo-Compact @{deviceId=$meta.deviceId;nodeId=$meta.nodeId;($field.JsonName)=$source.data}
$null=[Google.Protobuf.JsonParser]::Default.Parse($payload,$methods[$method].InputType)
Write-Host "$($meta.path) / $($meta.name) / $method / $($text.Length) 字符"
if(!$Apply){Write-Host '已检查原文和请求格式，未写入。';return}
if((Read-Host '确认已备份工程并核对 proposed.st，输入节点名以写入当前编辑器') -cne $meta.name){throw '已取消'}
$null=Test-CurrentSource
$reply=Invoke-IfaRpc $method $payload | ConvertFrom-Json
if($reply.code){throw $reply.message}
$after=Read-IfaNode @{deviceId=$meta.deviceId} $meta.nodeId
if($after.data.body -cne $text){throw '回读不一致，请在 iFA 中手动核对，不要重复提交'}
Write-Host '正文回读一致。请在 iFA 内检查和编译。'
