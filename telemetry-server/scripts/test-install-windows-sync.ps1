[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$installerPath = Join-Path $PSScriptRoot "install-windows-sync.ps1"
$tokens = $null
$parseErrors = $null
$installerAst = [System.Management.Automation.Language.Parser]::ParseFile(
    $installerPath,
    [ref]$tokens,
    [ref]$parseErrors
)
if ($parseErrors.Count -gt 0) {
    throw "安装脚本语法错误: $($parseErrors[0].Message)"
}

$disableFunction = $installerAst.Find({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] `
        -and $node.Name -eq "Disable-SyncAutomation"
}, $true)
if ($null -eq $disableFunction) { throw "未找到 Disable-SyncAutomation" }
if ($installerAst.Extent.Text -notmatch '(?s)if\s*\(\$NoSchedule\).*?Disable-SyncAutomation') {
    throw "-NoSchedule 未调用 Disable-SyncAutomation"
}
$requiredInstallPatterns = @(
    'Install-SyncBinary\s+\$BinaryDestination',
    '\$runner\s*\|\s*Set-Content\s+-LiteralPath\s+\$RunnerPath',
    '&\s*\$RunnerPath'
)
foreach ($pattern in $requiredInstallPatterns) {
    if ($installerAst.Extent.Text -notmatch $pattern) {
        throw "-NoSchedule 修复移除了安装或手动同步路径: $pattern"
    }
}

$script:taskRemoved = $false
$script:startupExists = $true
$script:calls = [System.Collections.Generic.List[string]]::new()
$expectedTaskName = "Amber Telemetry Sync"
$otherTaskName = "Unrelated Task"
$expectedStartupPath = "C:\MockStartup\Amber Telemetry Sync.vbs"

function Get-ScheduledTask {
    param([object]$ErrorAction)
    if (-not $script:taskRemoved) {
        [pscustomobject]@{ TaskName = $expectedTaskName; TaskPath = "\" }
    }
    [pscustomobject]@{ TaskName = $otherTaskName; TaskPath = "\" }
}

function Stop-ScheduledTask {
    param([object]$InputObject, [object]$ErrorAction)
    $script:calls.Add("stop:$($InputObject.TaskName)")
}

function Unregister-ScheduledTask {
    param([object]$InputObject, [switch]$Confirm, [object]$ErrorAction)
    $script:calls.Add("unregister:$($InputObject.TaskName)")
    if ($InputObject.TaskName -eq $expectedTaskName) { $script:taskRemoved = $true }
}

function Remove-Item {
    param([string]$LiteralPath, [switch]$Force, [object]$ErrorAction)
    $script:calls.Add("remove:$LiteralPath")
    if ($LiteralPath -eq $expectedStartupPath) { $script:startupExists = $false }
}

function Test-Path {
    param([string]$LiteralPath)
    return $LiteralPath -eq $expectedStartupPath -and $script:startupExists
}

. ([scriptblock]::Create($disableFunction.Extent.Text))
Disable-SyncAutomation `
    -ScheduledTaskName $expectedTaskName `
    -StartupScriptPath $expectedStartupPath

$expectedCalls = @(
    "stop:$expectedTaskName",
    "unregister:$expectedTaskName",
    "remove:$expectedStartupPath"
)
if (($script:calls -join "|") -ne ($expectedCalls -join "|")) {
    throw "禁用自动化调用不符合预期: $($script:calls -join ', ')"
}
if (-not $script:taskRemoved -or $script:startupExists) {
    throw "禁用自动化后仍残留计划任务或启动项"
}

Write-Host "install-windows-sync mock regression passed"
