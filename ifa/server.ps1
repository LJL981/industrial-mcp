$ErrorActionPreference='Stop'
[Console]::InputEncoding=[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
. "$PSScriptRoot/api.ps1"
. "$PSScriptRoot/hmi.ps1"
function New-IfaTool($name,$description,$required='',$optional=''){
 $props=@{}
 $needed=@($required.Split(' ') | Where-Object {$_})
 foreach($field in ($needed+@($optional.Split(' ')))){
  if(!$field){continue}
  $props[$field]=switch($field){
   'offset' {@{type='integer';minimum=0}}
   'limit' {@{type='integer';minimum=1;maximum=20000}}
   'section' {@{type='string';enum=@('body','variables','all')}}
   default {@{type='string';minLength=1}}
  }
 }
 @{name=$name;description=$description;inputSchema=@{type='object';properties=$props;required=$needed;additionalProperties=$false};annotations=@{readOnlyHint=($name -ne 'ifa_stage_st');destructiveHint=$false;openWorldHint=$false}}
}
$catalog=@(
 Get-ViewTools
 New-IfaTool ifa_project '读取当前 iFA 工程和 PLC 设备 ID'
 New-IfaTool ifa_nodes '列出程序树，可用 query 匹配路径或类型。offset 和 limit 按节点计，默认 80 条' 'deviceId' 'query offset limit'
 New-IfaTool ifa_hardware '读取工程硬件树，可按路径或类型搜索，默认 80 条' 'deviceId' 'query offset limit'
 New-IfaTool ifa_tasks '读取任务周期和程序绑定' 'deviceId'
 New-IfaTool ifa_read '读取程序、动作、变量表或数据类型。section 默认 all，body 为 ST 正文，variables 为变量。offset 和 limit 按 UTF-16 字符计，默认 12000' 'deviceId nodeId' 'section offset limit'
 New-IfaTool ifa_stage_st '仅在本机生成 ST 修改稿和原文备份。body 必须是完整的新正文，不含声明。不会写回 iFA' 'deviceId nodeId body'
)
function Invoke-IfaTool($name,$p){
 if($hmiMap.ContainsKey($name)){return Invoke-ViewTool $name $p}
 $tool=$catalog | Where-Object name -CEQ $name
 if(!$tool){throw '未知工具'}
 foreach($f in $tool.inputSchema.required){if($p[$f] -isnot [string] -or !$p[$f]){throw "缺少参数 $f"}}
 foreach($f in $p.Keys){if(!$tool.inputSchema.properties.ContainsKey($f)){throw "未知参数 $f"}}
 if($name -eq 'ifa_project'){return Get-ProjectInfo}
 $device=@{deviceId=([guid]$p.deviceId).ToString()}
 $start=[int]$p.offset
 $size=[int]($p.limit ?? 80)
 if($start -lt 0 -or $size -lt 1 -or $size -gt 20000){throw '分页参数越界'}
 switch($name){
  'ifa_tasks' {return @{tasks=@(Get-IfaData GetAllTasks $device)}}
  'ifa_stage_st' {return Save-IfaDraft $device ([guid]$p.nodeId).ToString() $p.body}
  'ifa_read' {
   $r=Read-IfaNode $device ([guid]$p.nodeId).ToString()
   $s=switch($p.section ?? 'all'){
    'body' {if(!$r.data.language){throw '该节点没有 ST 语言信息'}; [string]$r.data.body}
    'variables' {ConvertTo-Compact ($r.data.programUnit.variablesGroups ?? $r.data.variablesGroups ?? $r.data.variables ?? @())}
    'all' {ConvertTo-Compact $r.data}
    default {throw '无效 section'}
   }
   $count=[Math]::Min([int]($p.limit ?? 12000),$s.Length-$start)
   if($count -lt 0){throw 'offset 超过长度'}
   if($count -and [char]::IsHighSurrogate($s[$start+$count-1])){$count++}
   return @{node=$r.node;offset=$start;total=$s.Length;nextOffset=$start+$count;text=$s.Substring($start,$count)}
  }
  default {
   $key=if($name -eq 'ifa_nodes'){'GetProgramNodes'}else{'GetHardwareNodes'}
   $rows=@(Expand-IfaTree (Get-IfaData $key $device) | Where-Object { "$($_.path) $($_.type)".Contains([string]$p.query,[StringComparison]::OrdinalIgnoreCase) })
   return @{total=$rows.Count;items=@($rows | Select-Object -Skip $start -First $size)}
  }
 }
}
while($null -ne ($line=[Console]::ReadLine())){
 $reply=@{jsonrpc='2.0';id=$null}
 try{
  $q=ConvertFrom-Json -InputObject $line -AsHashtable -DateKind String
  if(!$q.Contains('id')){continue}
  $reply.id=$q.id
  switch -CaseSensitive ($q.method){
   'initialize' {
    $v=$q.params.protocolVersion
    if($v -notin '2024-11-05','2025-03-26','2025-06-18','2025-11-25'){$v='2025-06-18'}
    $reply.result=@{protocolVersion=$v;capabilities=@{tools=@{}};serverInfo=@{name='ifa-evolution-local';version='0.2.0'}}
   }
   'ping' {$reply.result=@{}}
   'tools/list' {$reply.result=@{tools=$catalog}}
   'tools/call' {
    try{$answer=ConvertTo-Compact (Invoke-IfaTool $q.params.name ($q.params.arguments ?? @{}));$failed=$false}
    catch{$answer=$_.Exception.Message;$failed=$true}
    $reply.result=@{isError=$failed;content=@(@{type='text';text=$answer})}
   }
   default {$reply.error=@{code=-32601;message='Method not found'}}
  }
 }catch{$reply.error=@{code=-32700;message=$_.Exception.Message}}
 [Console]::WriteLine((ConvertTo-Compact $reply))
}

