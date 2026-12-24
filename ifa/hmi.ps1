$viewAssembly=[Reflection.Assembly]::LoadFrom("$api\FA.View.OpenApi.Protocol.dll")
foreach($m in [FAGrpc.View.v1.IViewDeviceProtoServiceReflection]::Descriptor.Services.Methods){$methods[$m.Name]=$m}
$hmiMap=@{}
$hmiPending=@{}
function New-ViewTool($suffix,$rpc,$desc,$fields='',$write=$false){
 $toolName="ifa_hmi_$suffix"
 if(!$methods[$rpc]){throw "Missing API $rpc"}
 $props=@{}
 $required=@()
 foreach($token in $fields.Split(' ')){
  if(!$token){continue}
  $k=$token.TrimEnd('?')
  if($k -eq $token){$required+=$k}
  $props[$k]=switch($k){
   'elementIds' {@{type='array';minItems=1;uniqueItems=$true;items=@{type='integer';minimum=0}}}
   {$_ -in 'xPosition','yPosition'} {@{type='integer';minimum=0}}
   {$_ -in 'varElement','patch'} {@{type='object';minProperties=1}}
   {$_ -in 'listDiscreteAlarm','listAnalogAlarm'} {@{type='array';minItems=1;items=@{type='object'}}}
   default {@{type='string';minLength=1}}
  }
 }
 if($write){
  $props.confirm=@{type='string';description='仅经用户确认后传入预览返回的令牌，10 分钟内单次有效'}
  $desc+='。先不带 confirm 预览，经确认后用相同参数加 confirm 提交，随后回读核对。'
 }else{
  $props.offset=@{type='integer';minimum=0}
  $props.limit=@{type='integer';minimum=1;maximum=500}
  $desc+='。列表按条分页，默认 50 条。'
 }
 $hmiMap[$toolName]=@{rpc=$rpc;write=$write;props=$props;required=$required}
 @{name=$toolName;description=$desc;inputSchema=@{type='object';properties=$props;required=$required;additionalProperties=$false};annotations=@{readOnlyHint=(!$write);destructiveHint=$write;openWorldHint=$false}}
}
function Get-ViewTools {
 New-ViewTool devices GetHmis '列出 HMI，sName 对应 deviceName，sDeviceId 对应 deviceId'
 New-ViewTool tree GetViewChildrenNodes '查询组态树。省略 parentId 读取根目录，画面父节点类型 304，变量父节点 313' 'deviceId parentId?'
 New-ViewTool screens GetAllGraphNodes '列出画面及 identity' 'deviceId'
 New-ViewTool types GetAvailableGraphElement '查询可创建的控件中文名称和类型' 'deviceName graphType?'
 New-ViewTool elements GetScreenElements '列出画面控件，ElmId 用于属性读写' 'deviceName screenName elementType?'
 New-ViewTool screen GetScreenProperty '读取画面属性' 'deviceName screenName'
 New-ViewTool properties GetScreenElementProperty '按控件 ID 数组读取属性' 'deviceName screenName elementIds'
 New-ViewTool tables GetAllVarTableNodes '列出 HMI 变量表' 'deviceId'
 New-ViewTool variables GetVarTable '按变量表 identity 查询变量' 'deviceId nodeId'
 New-ViewTool links GetAllLinkers '查询通讯连接配置' 'deviceId'
 New-ViewTool discrete GetDiscreteAlarms '查询离散报警' 'deviceId'
 New-ViewTool analog GetAnalogAlarms '查询模拟报警' 'deviceId'
 New-ViewTool groups GetAllAlarmGroups '查询报警组' 'deviceId'
 New-ViewTool create_screen CreateGraphByName '在画面组下创建画面，parentId 来自 tree' 'deviceName parentId name' $true
 New-ViewTool create_element CreateScreenElement '创建控件，elementName 使用 types 返回的名称，坐标为像素' 'deviceName screenName elementName xPosition yPosition' $true
 New-ViewTool edit_screen UpdateScreenProperty '局部修改画面属性，例如 patch 为 {"BackGroundColor":"173451"}' 'deviceName screenName patch' $true
 New-ViewTool edit_elements UpdateScreenElementProperty '批量修改控件属性，patch 例如 {"TextContent":"主页","Size":"160,64"}，位置应回读确认' 'deviceName screenName elementIds patch' $true
 New-ViewTool create_table CreateVarTable '创建变量表' 'deviceId parentId name' $true
 New-ViewTool create_variable CreateVariable '创建 HMI 变量，varElement 至少含 name 和 dataType，建议参照同类型变量' 'deviceId nodeId varElement' $true
 New-ViewTool bind SetRelatedReferenceVariable '实验性，关联 HMI 变量与 PLC 符号' 'deviceName variableName plcName plcVariableName' $true
 New-ViewTool add_discrete CreateDiscreteAlarms '实验性，批量添加离散报警，字段见 README' 'deviceId listDiscreteAlarm' $true
 New-ViewTool add_analog CreateAnalogAlarms '实验性，批量添加模拟报警，字段见 README' 'deviceId listAnalogAlarm' $true
}
function Read-ViewResult($rpc,$params){
 $r=Invoke-IfaRpc $rpc (ConvertTo-Compact $params) | ConvertFrom-Json -AsHashtable -DateKind String
 if($r.code){throw "$rpc $($r.code) $($r.message)"}
 if($rpc -eq 'GetScreenElementProperty'){
  foreach($row in $r.propertyList){
   if(!$row.data){throw "控件不存在或无属性 $($row.elementId)"}
   $row.data=ConvertFrom-Json $row.data -AsHashtable -DateKind String
  }
  if($r.propertyList.Count -ne $params.elementIds.Count){throw '返回控件数量不符'}
  return ,$r.propertyList
 }
 if($rpc -eq 'GetScreenProperty'){return (ConvertFrom-Json $r.data -AsHashtable -DateKind String)}
 if(!$r.Contains('data') -and $methods[$rpc].OutputType.FindFieldByName('data').IsRepeated){return ,@()}
 return ,$r.data
}
function Invoke-ViewTool($name,$p){
 $spec=$hmiMap[$name]
 $rpc=$spec.rpc
 $body=[ordered]@{}
 foreach($k in $spec.required){if(!$p.Contains($k)){throw "缺少 $k"}}
 foreach($k in ($p.Keys | Sort-Object)){
  if(!$spec.props.ContainsKey($k)){throw "未知参数 $k"}
  $v=$p[$k]
  switch($spec.props[$k].type){
   string {if($v -isnot [string] -or !$v.Trim()){throw "无效字符串 $k"}}
   integer {if($v -isnot [long] -and $v -isnot [int] -or $v -lt 0 -or $v -gt 2147483647){throw "无效整数 $k"}}
   array {if($v -isnot [array] -or !$v.Count){throw "无效数组 $k"}}
   object {if($v -isnot [Collections.IDictionary] -or !$v.Count){throw "无效对象 $k"}}
  }
  if($k -notin 'offset','limit','confirm'){$body[$k]=$v}
 }
 if($rpc -eq 'GetViewChildrenNodes' -and !$body.parentId){$body.parentId=$body.deviceId}
 if(!$spec.write){
  $start=[int]$p.offset
  $size=[int]($p.limit ?? 50)
  if($size -lt 1 -or $size -gt 500){throw 'limit 超出范围'}
  $data=Read-ViewResult $rpc $body
  $result=@{}
  if($rpc -eq 'GetVarTable'){$result.table=$data.name;$data=@($data.variables | Where-Object {$_})}
  if($data -is [array]){
   $result.total=$data.Count
   $result.items=@($data | Select-Object -Skip $start -First $size)
  }else{$result.data=$data}
  return $result
 }
 $project=(Get-ProjectInfo).path
 if(!$project){throw '请先打开已保存的工程'}
 $devices=@(Get-IfaData GetHmis | Where-Object {if($body.deviceId){$_.sDeviceId -eq $body.deviceId}else{$_.sName -ceq $body.deviceName}})
 if($devices.Count -ne 1){throw '当前工程中找不到唯一的目标 HMI'}
 $before=$null
 if($body.patch){
  if($body.patch.Contains("Position") -or $body.patch.Contains("AbsoluteCenter")){ $positionWarning="部分版本的位置回读使用中心点，请通过 properties 核对实际坐标" }
  $target=@{deviceName=$body.deviceName;screenName=$body.screenName}
  if($body.elementIds){$target.elementIds=$body.elementIds;$before=Read-ViewResult GetScreenElementProperty $target}
  else{$before=Read-ViewResult GetScreenProperty $target}
  foreach($field in $body.patch.Keys){
   if($field -in 'Delete','Id','ElmId','EleType','Type'){throw "禁止修改 $field"}
   foreach($row in @($before)){
    $obj=if($body.elementIds){$row.data}else{$row}
    if(!$obj.Contains($field)){throw "属性不存在 $field"}
   }
  }
  $body.data=ConvertTo-Compact $body.patch
  $body.Remove('patch')
 }
 if($body.varElement){
  $v=$body.varElement
  if(!$v.name -or !$v.dataType){throw '缺少 name 或 dataType'}
  $v.length ??= 1
  $v.highRange ??= @{}
  $v.lowRange ??= @{}
  $v.linear ??= @{sourceEnd=10;valueEnd=100}
 }
 $json=ConvertTo-Compact $body
 $null=[Google.Protobuf.JsonParser]::Default.Parse($json,$methods[$rpc].InputType)
 $stamp=Get-Fingerprint @($project,$devices[0].sDeviceId,$rpc,$json,$before)
 foreach($key in @($hmiPending.Keys)){if($hmiPending[$key].until -lt [datetime]::UtcNow){$hmiPending.Remove($key)}}
 if(!$p.confirm){
  $token=[guid]::NewGuid().ToString('N')
  $hmiPending[$token]=@{stamp=$stamp;until=[datetime]::UtcNow.AddMinutes(10)}
  return @{applied=$false;warning=$positionWarning;project=$project;method=$rpc;request=$body;confirm=$token;before=$before}
 }
 $entry=$hmiPending[$p.confirm]
 $hmiPending.Remove($p.confirm)
 if(!$entry -or $entry.stamp -cne $stamp){throw '确认已过期或工程、请求、属性发生变化，请重新预览'}
 if((Get-ProjectInfo).path -cne $project){throw '当前工程已变化'}
 $result=Read-ViewResult $rpc $body
 if($null -eq $result -or $result -eq $false){throw '未收到成功结果，请先回读再决定是否重试'}
 $out=@{applied=$true;project=$project;method=$rpc;result=$result;note="iFA 已返回成功，未执行保存或下载"}
 if($target){
  try{
   $back=if($target.elementIds){Read-ViewResult GetScreenElementProperty $target}else{Read-ViewResult GetScreenProperty $target}
   $out.readback=@(foreach($row in @($back)){
    $obj=if($target.elementIds){$row.data}else{$row}
    $actual=@{}
    foreach($field in $p.patch.Keys){$actual[$field]=$obj[$field]}
    @{elementId=$row.elementId;actual=$actual}
   })
   $out.matches=($out.readback.Count -gt 0)
   foreach($item in $out.readback){foreach($field in $p.patch.Keys){
    if((ConvertTo-Compact $item.actual[$field]) -cne (ConvertTo-Compact $p.patch[$field])){$out.matches=$false}
   }}
  }catch{$out.matches=$false;$out.readbackError=$_.Exception.Message}
 }else{$out.note+="，请另行查询核对实际效果"}
 return $out
}

