$ErrorActionPreference = 'Stop'
$dll=if($env:KV_DLL){$env:KV_DLL}else{"$PSScriptRoot/../src/bin/Release/net10.0-windows/KeyenceKv.dll"}
Add-Type -Path $dll
$ok = '转换结果 OK (错误数量:0  警告数量:0)'
$ng = '转换结果 NG (错误数量:1  警告数量:0)'
$tests = @(
    @($ok,$true,$true),
    @(('转换结果 OK (错误数量:0  警告数量:1)'+"`n"+'[警告778]:测试'),$true,$true),
    @($ng,$true,$false),
    @('正在转换',$true,$false),
    @('转换失败',$true,$false),
    @('Build failed: 1 error',$true,$false),
    @('',$true,$false),
    @($ok,$false,$false),
    @(($ok+"`n"+$ok),$true,$false),
    @(($ng+"`n"+$ok),$true,$false),
    @(($ok+' 截断'),$true,$false),
    @(($ok+"`n"+'P(行:1)[错误 101]:测试'),$true,$false),
    @('转换结果 OK (错误数量:1  警告数量:0)',$true,$false),
    @('转换结果 OK (错误数量:0  警告数量:1)',$true,$false),
    @(('转换结果 OK (错误数量:0  警告数量:1)'+"`n"+'P(行:1)[警告 101]:检查'),$true,$true)
)
foreach ($row in $tests) {
    $result = [KvStudioMcp.Services.OutputParser]::Parse($row[0],$row[1])
    if ($result.Passed -ne $row[2]) {throw "Unexpected result for $row"}
}
"Parser passed $($tests.Count) cases"

