$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing,System.Windows.Forms
$dll=if($env:KV_DLL){$env:KV_DLL}else{Join-Path $PSScriptRoot "../src/bin/Release/net10.0-windows/KeyenceKv.dll"}
$t=[Reflection.Assembly]::LoadFrom((Resolve-Path $dll)).GetType("DiagnosticRows")
$names=[string[]]@("Pump","Conveyor")
$trace=$t.GetConstructors()[0].Invoke([object[]]@(,$names))
$page=[Drawing.Bitmap]::new(360,60)
try{
    $trace.Page($page,"output-00.png",20,2)
    $files=[Collections.Generic.List[string]]::new()
    $files.Add("output-00.png")
    $text="output-00.png`t17`t转换结果NG(错误数量:1 警告数量:1)`noutput-00.png`t57`tWrong(行:00001)[错误214]:消息`noutput-00.png`t58`t[Test]`noutput-00.png`t94`tOther(行:003)(ST行:05)[警告101]:检查"
    $v=$trace.Parse($text,3,$files)
    if ($v.candidates.Count -ne 2 -or $v.summaryCandidate.warnings -ne 1 -or $v.summaryCandidate.errors -ne 1){throw "Summary or row count"}
    if ($v.candidates[0].module -or $v.candidates[0].raw -notlike "*Test*" -or $v.candidates[0].pageRow -ne 2){throw "Misattribution or split row"}
    if ($v.candidates[1].stLine -ne "05" -or $v.candidates[1].code -ne "101"){throw "ST warning"}
    $missing=$trace.Parse("other.png`t16`tNG(错误数量:0 警告数量:0)",5,$files)
    if (!$missing.truncated -or $missing.summaryCandidate){throw "Truncation or unknown page"}
    $text="output-00.png`t17`t转换结果OK(错误数量:0 警告数量:2)`noutput-00.png`t57`t眚778]:测试`noutput-00.png`t96`t[警告778]:另一项"
    $w=$trace.Parse($text,3,$files)
    if($w.candidates.Count -ne 2 -or $w.candidates[0].severitySource -ne "ocr_summary_candidate" -or $w.candidates[1].module){throw "Unlocated warning handling"}
    if($trace.Parse($text.Replace("数量:2","数量:3"),3,$files).candidates.Count -ne 1){throw "Ambiguous severity should stay unresolved"}
    "Diagnostic evidence checks passed"
}finally{$page.Dispose()}
