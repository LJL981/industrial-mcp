$api='C:\Inovance\iFA Evolution\Bin\Api'
foreach($name in 'Google.Protobuf','Grpc.Core.Api','FA.Platform.OpenApi.Protocol','FA.Logic.OpenApi.Protocol'){
 $a=[Reflection.Assembly]::LoadFrom("$api\$name.dll")
 
}
$methods=@{}
foreach($d in [FAGrpc.v1.IProjectServiceReflection]::Descriptor,[FAGrpc.Logic.v1.ILogicDeviceServiceReflection]::Descriptor,[FAGrpc.v1.IGeneralServiceReflection]::Descriptor){foreach($m in $d.Services.Methods){$methods[$m.Name]=$m}}
$handler=[Net.Http.HttpClientHandler]::new()
$handler.UseProxy=$false
$handler.AllowAutoRedirect=$false
$http=[Net.Http.HttpClient]::new($handler)
$http.Timeout=[timespan]::FromSeconds(8)
function Invoke-IfaRpc($key,$body='{}'){
 $m=$methods[$key]
 $obj=[Google.Protobuf.JsonParser]::Default.Parse($body,$m.InputType)
 $b=[Google.Protobuf.MessageExtensions]::ToByteArray($obj)
 $req=[Net.Http.HttpRequestMessage]::new('POST',"http://127.0.0.1:9000/$($m.Service.FullName)/$key")
 $req.Version=[version]'2.0'
 $req.VersionPolicy='RequestVersionExact'
 $req.Headers.Add('TE','trailers')
 $req.Content=[Net.Http.ByteArrayContent]::new([byte[]](@(0)+[BitConverter]::GetBytes([Net.IPAddress]::HostToNetworkOrder([int]$b.Length))+$b))
 $req.Content.Headers.ContentType='application/grpc'
 try {
 $res=$http.SendAsync($req).GetAwaiter().GetResult()
 $bytes=$res.Content.ReadAsByteArrayAsync().Result
 if($bytes.Length -lt 5 -or $bytes[0] -ne 0 -or ([Net.IPAddress]::NetworkToHostOrder([BitConverter]::ToInt32($bytes,1))) -ne ($bytes.Length-5) -or ($res.TrailingHeaders.Contains("grpc-status") -and ($res.TrailingHeaders.GetValues("grpc-status") -join "") -ne "0")){throw "$($res.StatusCode) $($res.Headers) $($res.TrailingHeaders)"}
 $m.OutputType.Parser.ParseFrom($bytes,5,($bytes.Length-5)).ToString()
 } finally { $req.Dispose(); if($res){$res.Dispose()} }
}
function ConvertTo-Compact($value){ ConvertTo-Json -InputObject $value -Depth 90 -Compress -WarningAction Stop }
function Get-IfaData($method,$parameters=@{}){
 $r=Invoke-IfaRpc $method (ConvertTo-Compact $parameters) | ConvertFrom-Json -AsHashtable -DateKind String
 if($r.code){throw "$method $($r.code) $($r.message)"}
 $r.data
}
function Get-ProjectInfo {
 if(!(Get-IfaData HasActiveProject)){throw '请先在 iFA 中打开工程'}
 $h=(Get-IfaData GetSolutionSummary).HeadField
 @{name=$h.Name;path=$h.SlnPath;version=$h.iFAVersionField;devices=@(Get-IfaData GetAllLogicDevices)}
}
function Expand-IfaTree($nodes,$prefix="",$seen=@{}){
 if(!$prefix){$nodes=$nodes | Sort-Object {if($_.children){0}else{1}} -Stable}
 foreach($node in $nodes){
  if($node.identity -and $seen[$node.identity]){continue}
  if($node.identity){$seen[$node.identity]=$true}
  $path="$prefix/$($node.name)"
  [ordered]@{name=$node.name;type=$node.type;nodeId=$node.identity;path=$path}
  if($node.children){Expand-IfaTree $node.children $path $seen}
 }
}
$readers=@{Logic_PRG='GetSTProgram';Logic_FB='GetSTFunctionBlock';Logic_FUN='GetSTFunction';Logic_GV='GetGlobalVarsTable';Logic_Struct='GetStructType';Logic_Enum='GetEnumType';Logic_POU_Action='GetSTAction';Logic_POU_Method='GetSTMethod';Logic_Union='GetUnionType';Logic_Alias='GetAliasType'}
function Read-IfaNode($device,$id){
 $item=Expand-IfaTree (Get-IfaData GetProgramNodes $device) | Where-Object { $_.nodeId -eq $id } | Select-Object -First 1
 if(!$item -or !$readers[$item.type]){throw '找不到节点或不支持该类型'}
 $key=$readers[$item.type]
 $data=Get-IfaData $key ($device+@{nodeId=$id})
 if(!$data){throw '节点无可读取数据'}
 [ordered]@{node=$item;data=$data;reader=$key}
}
function Get-Fingerprint($value){
 [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes((ConvertTo-Compact $value))))
}
function Save-IfaDraft($device,$id,$body){
 $project=Get-ProjectInfo
 $source=Read-IfaNode $device $id
 if($source.node.type -notin 'Logic_PRG','Logic_FB','Logic_FUN' -or $source.data.language -ne 'ST'){throw '仅支持 ST 程序、函数、功能块'}
 if(!$body.Trim() -or !$project.path -or $body -ceq $source.data.body){throw '正文为空、路径缺失或无变化'}
 $dir=Join-Path $PSScriptRoot "drafts/$([guid]::NewGuid())"
 [void][IO.Directory]::CreateDirectory($dir)
 $meta=@{path=$project.path;deviceId=$device.deviceId;nodeId=$id;hash=Get-Fingerprint $source;name=$source.node.name}
 [IO.File]::WriteAllText("$dir/original.st",[string]$source.data.body)
 [IO.File]::WriteAllText("$dir/proposed.st",$body)
 [IO.File]::WriteAllText("$dir/metadata.json",(ConvertTo-Compact $meta))
 @{draft=$dir;name=$meta.name;applied=$false}
}




