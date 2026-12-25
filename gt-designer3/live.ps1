$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
$automation = [System.Windows.Automation.AutomationElement]
$items = foreach ($process in Get-Process -Name GTD3,GTD3_2000,GTD3_3000 -ErrorAction SilentlyContinue) {
    $handle = $process.MainWindowHandle
    if ($handle -eq [IntPtr]::Zero) {continue}
    try { $window = $automation::FromHandle($handle) } catch { continue }
    if ($null -eq $window) {continue}
    $result = [ordered]@{pid=$process.Id; title=$process.MainWindowTitle; executable=$process.Path}
    $nodes = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
    $panes = foreach ($node in $nodes) {
        $item = $node.Current
        if ($item.IsOffscreen) {continue}
        $name = $item.Name
        if (!$name) {continue}
        switch -Regex ($item.ClassName) {
            '^Static$' {if ($name -match '^MELSOFT GT Designer3 Version [\d.]+[A-Z]$') {$result.about=$name}}
            '^#32770$' {if ($name -match '^GT\S+.*\d+x\d+') {$result.model=$name} else {$name}}
            '^Afx:|^XTPDockingPaneTabbedContainer$' {$name}
        }
        if ($item.ControlType.ProgrammaticName -eq 'ControlType.TreeItem') {$name}
    }
    $result.visible_panes_and_tree = @($panes | Select-Object -Unique -First 250)
    $result
}
ConvertTo-Json -InputObject @($items) -Depth 5 -Compress
