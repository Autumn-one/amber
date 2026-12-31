[CmdletBinding()]
param(
    [string]$ServerUrl,
    [securestring]$Token,
    [string]$Fingerprint,
    [string]$Repository = "Autumn-one/amber",
    [string]$ReleaseTag = "telemetry-latest",
    [string]$BinaryPath,
    [string]$InstallDirectory = (Join-Path $env:LOCALAPPDATA "AmberTelemetrySync"),
    [string]$DestinationDirectory = (Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Amber Telemetry"),
    [string]$TaskName = "Amber Telemetry Sync",
    [ValidateRange(5, 1440)]
    [int]$IntervalMinutes = 30,
    [switch]$NoSchedule
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Read-RequiredValue([string]$Prompt, [string]$Current) {
    if (-not [string]::IsNullOrWhiteSpace($Current)) { return $Current.Trim() }
    $value = Read-Host $Prompt
    if ([string]::IsNullOrWhiteSpace($value)) { throw "$Prompt 不能为空" }
    return $value.Trim()
}

function Install-SyncBinary([string]$Destination) {
    $temporary = "$Destination.new"
    Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue
    if (-not [string]::IsNullOrWhiteSpace($BinaryPath)) {
        Copy-Item -LiteralPath $BinaryPath -Destination $temporary -Force
    } else {
        $asset = "amber-telemetry-windows-amd64.exe"
        $releaseRoot = "https://github.com/$Repository/releases/download/$ReleaseTag"
        Invoke-WebRequest -UseBasicParsing -Uri "$releaseRoot/$asset" -OutFile $temporary
        $checksumFile = "$temporary.sha256"
        try {
            Invoke-WebRequest -UseBasicParsing -Uri "$releaseRoot/$asset.sha256" -OutFile $checksumFile
            $expected = ((Get-Content -Raw $checksumFile).Trim() -split "\s+")[0].ToLowerInvariant()
            $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $temporary).Hash.ToLowerInvariant()
            if ($actual -ne $expected) { throw "同步程序 SHA-256 校验失败" }
        } finally {
            Remove-Item -LiteralPath $checksumFile -Force -ErrorAction SilentlyContinue
        }
    }
    Move-Item -LiteralPath $temporary -Destination $Destination -Force
}

$ServerUrl = Read-RequiredValue "服务器地址（例如 https://1.2.3.4:8787）" $ServerUrl
if ($null -eq $Token) {
    $Token = Read-Host "管理令牌" -AsSecureString
}
if ($null -eq $Token -or $Token.Length -eq 0) { throw "管理令牌不能为空" }
if ($ServerUrl.StartsWith("https://", [StringComparison]::OrdinalIgnoreCase)) {
    $Fingerprint = Read-RequiredValue "服务器证书 SHA-256 指纹" $Fingerprint
}
if ($null -eq $Fingerprint) { $Fingerprint = "" }

New-Item -ItemType Directory -Path $InstallDirectory -Force | Out-Null
New-Item -ItemType Directory -Path $DestinationDirectory -Force | Out-Null
$BinaryDestination = Join-Path $InstallDirectory "amber-telemetry.exe"
$ConfigPath = Join-Path $InstallDirectory "config.json"
$RunnerPath = Join-Path $InstallDirectory "sync.ps1"
$LoopPath = Join-Path $InstallDirectory "sync-loop.ps1"
$DatabasePath = Join-Path $DestinationDirectory "telemetry.db"
$LogPath = Join-Path $InstallDirectory "sync.log"
$StartupPath = Join-Path ([Environment]::GetFolderPath("Startup")) "$TaskName.vbs"

function Stop-ExistingSyncLoop {
    $pidPath = Join-Path $InstallDirectory "sync-loop.pid"
    if (-not (Test-Path -LiteralPath $pidPath)) { return }
    $candidate = [int](Get-Content -Raw -LiteralPath $pidPath)
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$candidate" -ErrorAction SilentlyContinue
    if ($null -ne $process -and $process.CommandLine -like "*$LoopPath*") {
        Stop-Process -Id $candidate -Force -ErrorAction SilentlyContinue
        Wait-Process -Id $candidate -Timeout 10 -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
}

function Disable-SyncAutomation([string]$ScheduledTaskName, [string]$StartupScriptPath) {
    $matchingTasks = @(
        Get-ScheduledTask -ErrorAction SilentlyContinue |
            Where-Object { $_.TaskName -eq $ScheduledTaskName -and $_.TaskPath -eq "\" }
    )
    foreach ($scheduledTask in $matchingTasks) {
        Stop-ScheduledTask -InputObject $scheduledTask -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -InputObject $scheduledTask -Confirm:$false -ErrorAction Stop
    }

    $remainingTasks = @(
        Get-ScheduledTask -ErrorAction SilentlyContinue |
            Where-Object { $_.TaskName -eq $ScheduledTaskName -and $_.TaskPath -eq "\" }
    )
    if ($remainingTasks.Count -gt 0) {
        throw "无法注销计划任务: $ScheduledTaskName"
    }

    Remove-Item -LiteralPath $StartupScriptPath -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $StartupScriptPath) {
        throw "无法删除启动项: $StartupScriptPath"
    }
}

if ($NoSchedule) {
    try {
        Disable-SyncAutomation -ScheduledTaskName $TaskName -StartupScriptPath $StartupPath
    } finally {
        Stop-ExistingSyncLoop
    }
} else {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Stop-ExistingSyncLoop
}
Install-SyncBinary $BinaryDestination

$configuration = [ordered]@{
    server_url = $ServerUrl.TrimEnd("/")
    fingerprint = $Fingerprint.Trim()
    encrypted_token = ($Token | ConvertFrom-SecureString)
    database_path = $DatabasePath
    interval_minutes = $IntervalMinutes
}
$configuration | ConvertTo-Json | Set-Content -LiteralPath $ConfigPath -Encoding UTF8

$runner = @'
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$installDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$config = Get-Content -Raw (Join-Path $installDirectory "config.json") | ConvertFrom-Json
$secureToken = ConvertTo-SecureString $config.encrypted_token
$credential = New-Object System.Net.NetworkCredential("", $secureToken)
$env:AMBER_TELEMETRY_TOKEN = $credential.Password
$binary = Join-Path $installDirectory "amber-telemetry.exe"
$log = Join-Path $installDirectory "sync.log"
try {
    $arguments = @("sync", "-url", $config.server_url, "-output", $config.database_path)
    if (-not [string]::IsNullOrWhiteSpace($config.fingerprint)) {
        $arguments += @("-fingerprint", $config.fingerprint)
    }
    $result = & $binary @arguments 2>&1
    $exitCode = $LASTEXITCODE
    Add-Content -LiteralPath $log -Encoding UTF8 -Value (
        "{0:o} exit={1} {2}" -f (Get-Date), $exitCode, ($result -join " ")
    )
    if ($exitCode -ne 0) { throw "同步失败，退出代码 $exitCode" }
} finally {
    Remove-Item Env:AMBER_TELEMETRY_TOKEN -ErrorAction SilentlyContinue
}
'@
$runner | Set-Content -LiteralPath $RunnerPath -Encoding UTF8

$mutexName = "Local\" + ($TaskName -replace '[^A-Za-z0-9_.-]', '_')
$loop = @'
Set-StrictMode -Version Latest
$ErrorActionPreference = "Continue"
$createdNew = $false
$mutex = New-Object System.Threading.Mutex($true, "__MUTEX__", [ref]$createdNew)
if (-not $createdNew) { exit 0 }
$installDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$pidPath = Join-Path $installDirectory "sync-loop.pid"
$logPath = Join-Path $installDirectory "sync.log"
Set-Content -LiteralPath $pidPath -Value $PID -Encoding ASCII
try {
    while ($true) {
        try {
            & (Join-Path $installDirectory "sync.ps1")
        } catch {
            Add-Content -LiteralPath $logPath -Encoding UTF8 -Value (
                "{0:o} loop_error={1}" -f (Get-Date), $_.Exception.Message
            )
        }
        Start-Sleep -Seconds (__INTERVAL__ * 60)
    }
} finally {
    Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
    $mutex.ReleaseMutex()
    $mutex.Dispose()
}
'@
$loop = $loop.Replace("__MUTEX__", $mutexName).Replace("__INTERVAL__", [string]$IntervalMinutes)
$loop | Set-Content -LiteralPath $LoopPath -Encoding UTF8

& $RunnerPath

$AutomationMode = "未启用"
if (-not $NoSchedule) {
    $windowsPowerShell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"

    try {
        $action = New-ScheduledTaskAction `
            -Execute $windowsPowerShell `
            -Argument "-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$RunnerPath`""
        $repeatingTrigger = New-ScheduledTaskTrigger `
            -Once `
            -At (Get-Date).AddMinutes(1) `
            -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes)
        $logonTrigger = New-ScheduledTaskTrigger -AtLogOn
        Register-ScheduledTask `
            -TaskName $TaskName `
            -Action $action `
            -Trigger @($repeatingTrigger, $logonTrigger) `
            -Description "自动同步 Amber 遥测 SQLite 数据库" `
            -Force `
            -ErrorAction Stop | Out-Null
        Stop-ExistingSyncLoop
        Remove-Item -LiteralPath $StartupPath -Force -ErrorAction SilentlyContinue
        $AutomationMode = "计划任务"
    } catch {
        Stop-ExistingSyncLoop
        $vbs = 'CreateObject("WScript.Shell").Run """{0}"" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File ""{1}""", 0, False' -f $windowsPowerShell, $LoopPath
        $vbs | Set-Content -LiteralPath $StartupPath -Encoding ASCII
        Start-Process `
            -FilePath (Join-Path $env:SystemRoot "System32\wscript.exe") `
            -ArgumentList "`"$StartupPath`"" `
            -WindowStyle Hidden
        $AutomationMode = "用户启动项后台同步（计划任务不可用）"
    }
}

Write-Host "Amber 遥测同步已安装" -ForegroundColor Green
Write-Host "本地数据库: $DatabasePath"
if (-not $NoSchedule) {
    Write-Host "自动同步: $AutomationMode，每 $IntervalMinutes 分钟"
}
