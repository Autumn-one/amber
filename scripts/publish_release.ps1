[CmdletBinding()]
param(
    [switch]$Publish,
    [string]$Version = "",
    [string]$NotesFile = "",
    [ValidateRange(15, 180)][int]$StartupTimeoutSeconds = 45,
    [switch]$SkipInstallVerification,
    [switch]$SelfTest
)

$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
if ($PSVersionTable.PSVersion.Major -lt 6) { chcp 65001 | Out-Null }
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$script:Root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$script:StatePath = Join-Path $script:Root ".build-cache\app-release-state.json"
$script:LogPath = Join-Path $env:APPDATA "Amber\logs\amber.log"
$script:UninstallRegistryPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{0D785DE8-6541-4BC7-A0FC-34B69D8B50A8}_is1"

function Write-ReleaseStep([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Invoke-NativeChecked {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [string[]]$Arguments = @(),
        [string]$Label = $Executable
    )
    & $Executable @Arguments | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "$Label 失败（退出码 $LASTEXITCODE）"
    }
}

function Get-NativeText {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [string[]]$Arguments = @(),
        [string]$Label = $Executable
    )
    $output = @(& $Executable @Arguments 2>&1)
    if ($LASTEXITCODE -ne 0) {
        throw "$Label 失败（退出码 $LASTEXITCODE）: $($output -join [Environment]::NewLine)"
    }
    return ($output -join [Environment]::NewLine).Trim()
}

function Get-NormalPath([string]$Path) {
    return [IO.Path]::GetFullPath($Path).TrimEnd([char[]]"\/")
}

function Test-SamePath([string]$Left, [string]$Right) {
    return (Get-NormalPath $Left).Equals(
        (Get-NormalPath $Right), [StringComparison]::OrdinalIgnoreCase)
}

function Assert-SemVersion([string]$Value) {
    if ($Value -notmatch '^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$') {
        throw "版本号不是有效 SemVer: $Value"
    }
}

function Compare-SemVersion([string]$Left, [string]$Right) {
    Assert-SemVersion $Left
    Assert-SemVersion $Right
    $leftVersion = [System.Management.Automation.SemanticVersion]$Left
    $rightVersion = [System.Management.Automation.SemanticVersion]$Right
    return $leftVersion.CompareTo($rightVersion)
}

function Get-NextVersion([string]$Current, [string]$Channel) {
    Assert-SemVersion $Current
    $channelValue = $Channel.Trim().ToLowerInvariant()
    if ($channelValue -eq "beta") {
        if ($Current -match '^(\d+)\.(\d+)\.(\d+)-beta\.(\d+)$') {
            return "$($Matches[1]).$($Matches[2]).$($Matches[3])-beta.$([int]$Matches[4] + 1)"
        }
        if ($Current -match '^(\d+)\.(\d+)\.(\d+)$') {
            return "$($Matches[1]).$($Matches[2]).$([int]$Matches[3] + 1)-beta.1"
        }
        throw "beta 频道无法自动递增当前版本 $Current；请通过 -Version 指定下一版本"
    }
    if ($channelValue -eq "stable") {
        if ($Current -match '^(\d+)\.(\d+)\.(\d+)-') {
            return "$($Matches[1]).$($Matches[2]).$($Matches[3])"
        }
        if ($Current -match '^(\d+)\.(\d+)\.(\d+)$') {
            return "$($Matches[1]).$($Matches[2]).$([int]$Matches[3] + 1)"
        }
    }
    throw "不支持自动递增发布频道: $Channel"
}

function Get-ProjectVersion {
    $path = Join-Path $script:Root "pyproject.toml"
    $content = [IO.File]::ReadAllText($path)
    $match = [regex]::Match(
        $content,
        '(?ms)^\[project\]\s*.*?^version\s*=\s*"([^"]+)"')
    if (-not $match.Success) { throw "pyproject.toml 缺少 [project].version" }
    Assert-SemVersion $match.Groups[1].Value
    return $match.Groups[1].Value
}

function Get-BuildCommitFromBuildId([string]$BuildId) {
    $match = [regex]::Match($BuildId, '\+g([0-9a-fA-F]{7,40})(?:\.dirty)?$')
    if (-not $match.Success) { throw "构建身份缺少有效 commit: $BuildId" }
    return $match.Groups[1].Value.ToLowerInvariant()
}

function Set-ProjectVersion([string]$NewVersion) {
    Assert-SemVersion $NewVersion
    $path = Join-Path $script:Root "pyproject.toml"
    $content = [IO.File]::ReadAllText($path)
    $pattern = '(?ms)(^\[project\]\s*.*?^version\s*=\s*")[^"]+("\s*$)'
    $matches = [regex]::Matches($content, $pattern)
    if ($matches.Count -ne 1) {
        throw "pyproject.toml 的 [project].version 匹配数量异常: $($matches.Count)"
    }
    $updated = [regex]::Replace(
        $content,
        $pattern,
        { param($match) $match.Groups[1].Value + $NewVersion + $match.Groups[2].Value },
        1)
    [IO.File]::WriteAllText($path, $updated, [Text.UTF8Encoding]::new($false))
}

function Get-TrackedStatus {
    $status = Get-NativeText "git" @("status", "--porcelain", "--untracked-files=no") "Git 状态检查"
    return $status
}

function Get-UnreleasedSubjects([string]$CurrentVersion) {
    $entries = @((Get-NativeText "git" @("log", "--format=%H`t%s") "Git 历史读取") -split "`r?`n")
    $expected = "chore(release): bump version to $CurrentVersion"
    $baseline = $null
    foreach ($entry in $entries) {
        $parts = $entry -split "`t", 2
        if ($parts.Count -eq 2 -and $parts[1] -eq $expected) {
            $baseline = $parts[0]
            break
        }
    }
    $arguments = @("log", "--format=%s", "--reverse")
    if ($baseline) { $arguments += "$baseline..HEAD" }
    $subjects = Get-NativeText "git" $arguments "未发布提交读取"
    if ([string]::IsNullOrWhiteSpace($subjects)) { return @() }
    return @($subjects -split "`r?`n" | Where-Object {
        $_ -and $_ -notmatch '^chore\(release\): bump version to '
    })
}

function Get-PublicRelease([string]$Repository, [string]$Tag) {
    $escapedTag = [Uri]::EscapeDataString($Tag)
    $url = "https://api.github.com/repos/$Repository/releases/tags/$escapedTag"
    try {
        return Invoke-RestMethod -Headers @{
            "User-Agent" = "Amber-App-Release/1"
            "Accept" = "application/vnd.github+json"
        } -Uri $url
    } catch {
        $response = $_.Exception.Response
        if ($null -ne $response -and [int]$response.StatusCode -eq 404) { return $null }
        throw
    }
}

function Read-Settings {
    $path = Join-Path $script:Root "release-manager-settings.json"
    if (-not (Test-Path -LiteralPath $path)) {
        throw "缺少 release-manager-settings.json；请先运行 release-manager.bat 保存配置"
    }
    $settings = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($name in @("repository", "projectDirectory", "channel", "npmPackage")) {
        if ([string]::IsNullOrWhiteSpace([string]$settings.$name)) {
            throw "release-manager-settings.json 缺少 $name"
        }
    }
    if (-not (Test-SamePath ([string]$settings.projectDirectory) $script:Root)) {
        throw "发布管理器项目目录不是当前仓库: $($settings.projectDirectory)"
    }
    if ([string]$settings.channel -notin @("beta", "stable")) {
        throw "发布频道只允许 beta 或 stable"
    }
    return $settings
}

function Read-State {
    if (-not (Test-Path -LiteralPath $script:StatePath)) { return $null }
    try {
        return Get-Content -LiteralPath $script:StatePath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        throw "发布状态文件无效: $script:StatePath"
    }
}

function Save-State($State) {
    $directory = Split-Path -Parent $script:StatePath
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
    $json = $State | ConvertTo-Json -Depth 8
    [IO.File]::WriteAllText(
        $script:StatePath, $json + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
}

function New-ReleaseNotes([string]$TargetVersion, [string[]]$Subjects, [bool]$Signed) {
    $lines = @("Amber $TargetVersion", "", "本次更新：")
    if ($Subjects.Count -eq 0) {
        $lines += "- 完成自动化构建、发布与实机验证"
    } else {
        $lines += @($Subjects | ForEach-Object { "- $_" })
    }
    if (-not $Signed) {
        $lines += @(
            "",
            "注意：当前安装包未进行代码签名，Windows 可能显示 SmartScreen 提示。"
        )
    }
    return ($lines -join [Environment]::NewLine) + [Environment]::NewLine
}

function Get-KnownAmberProcesses([string[]]$KnownPaths) {
    $normalPaths = @($KnownPaths | Where-Object { $_ } | ForEach-Object { Get-NormalPath $_ })
    return @(Get-CimInstance Win32_Process -Filter "Name = 'Amber.exe'" -ErrorAction SilentlyContinue |
        Where-Object {
            $candidate = [string]$_.ExecutablePath
            $candidate -and $normalPaths -contains (Get-NormalPath $candidate)
        })
}

function Stop-KnownAmberProcesses([string[]]$KnownPaths) {
    $normalPaths = @($KnownPaths | Where-Object { $_ } | ForEach-Object { Get-NormalPath $_ })
    foreach ($processInfo in @(Get-KnownAmberProcesses $KnownPaths)) {
        $process = Get-Process -Id $processInfo.ProcessId -ErrorAction SilentlyContinue
        if ($null -eq $process) { continue }
        Write-Host "停止 Amber PID=$($process.Id) path=$($processInfo.ExecutablePath)"
        try { $null = $process.CloseMainWindow() } catch { }
        $deadline = [DateTimeOffset]::Now.AddSeconds(5)
        while ([DateTimeOffset]::Now -lt $deadline -and -not $process.HasExited) {
            Start-Sleep -Milliseconds 200
            $process.Refresh()
        }
        if (-not $process.HasExited) {
            $confirmed = Get-CimInstance Win32_Process -Filter "ProcessId = $($process.Id)" -ErrorAction SilentlyContinue
            if ($null -eq $confirmed -or -not ($normalPaths -contains (Get-NormalPath ([string]$confirmed.ExecutablePath)))) {
                throw "Amber 进程身份在强制终止前发生变化，已停止操作"
            }
            Stop-Process -Id $process.Id -Force
            Wait-Process -Id $process.Id -Timeout 10 -ErrorAction SilentlyContinue
        }
    }
}

function Read-SharedText([string]$Path) {
    $share = [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete
    $stream = [IO.File]::Open(
        $Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, $share)
    try {
        $reader = [IO.StreamReader]::new($stream, [Text.Encoding]::UTF8, $true)
        try { return $reader.ReadToEnd() } finally { $reader.Dispose() }
    } finally {
        $stream.Dispose()
    }
}

function Get-LogLength {
    if (-not (Test-Path -LiteralPath $script:LogPath)) { return 0 }
    try { return (Read-SharedText $script:LogPath).Length } catch { return 0 }
}

function Read-LogSince([int]$Offset) {
    if (-not (Test-Path -LiteralPath $script:LogPath)) { return "" }
    try {
        $content = Read-SharedText $script:LogPath
        if ($content.Length -lt $Offset) { return $content }
        return $content.Substring($Offset)
    } catch { return "" }
}

function Wait-AmberHealthy {
    param(
        [Parameter(Mandatory = $true)][string]$ExecutablePath,
        [Parameter(Mandatory = $true)][string]$BuildId,
        [Parameter(Mandatory = $true)][int]$LogOffset,
        [int]$ProcessId = 0
    )
    $expectedPath = Get-NormalPath $ExecutablePath
    $deadline = [DateTimeOffset]::Now.AddSeconds($StartupTimeoutSeconds)
    do {
        $candidates = if ($ProcessId -gt 0) {
            @(Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue)
        } else {
            @(Get-CimInstance Win32_Process -Filter "Name = 'Amber.exe'" -ErrorAction SilentlyContinue)
        }
        $match = $candidates | Where-Object {
            $_.ExecutablePath -and (Get-NormalPath ([string]$_.ExecutablePath)) -eq $expectedPath
        } | Select-Object -First 1
        if ($null -ne $match) {
            $segment = Read-LogSince $LogOffset
            $started = $segment.Contains("Starting Amber build=$BuildId frozen=True")
            $frontend = $segment.Contains("Frontend selected:")
            if ($started -and $frontend) {
                $process = Get-Process -Id $match.ProcessId -ErrorAction Stop
                Start-Sleep -Seconds 2
                $process.Refresh()
                if ($process.HasExited -or -not $process.Responding) {
                    throw "Amber 启动后未保持健康响应: $ExecutablePath"
                }
                $latestSegment = Read-LogSince $LogOffset
                if ($latestSegment -match '(?m)CRITICAL .*Unhandled|Webview main loop failed') {
                    throw "Amber 启动日志出现致命错误: $script:LogPath"
                }
                return $match
            }
        }
        Start-Sleep -Milliseconds 500
    } while ([DateTimeOffset]::Now -lt $deadline)
    throw "Amber 未在 $StartupTimeoutSeconds 秒内通过启动健康检查: $ExecutablePath"
}

function Invoke-JsonWithRetry([string]$Url, [scriptblock]$Validate, [string]$Label) {
    $lastError = $null
    for ($attempt = 1; $attempt -le 30; $attempt++) {
        try {
            $separator = if ($Url.Contains("?")) { "&" } else { "?" }
            $value = Invoke-RestMethod -Headers @{
                "User-Agent" = "Amber-App-Release/1"
                "Cache-Control" = "no-cache"
            } -Uri ($Url + $separator + "verify=" + [Guid]::NewGuid().ToString("N"))
            & $Validate $value
            return $value
        } catch {
            $lastError = $_
            if ($attempt -lt 30) { Start-Sleep -Seconds 2 }
        }
    }
    throw "$Label 在公开网络上验证失败: $($lastError.Exception.Message)"
}

function Download-WithRetry([string]$Url, [string]$Destination) {
    $lastError = $null
    for ($attempt = 1; $attempt -le 5; $attempt++) {
        try {
            if (Test-Path -LiteralPath $Destination) {
                Remove-Item -LiteralPath $Destination -Force
            }
            Invoke-WebRequest -Headers @{
                "User-Agent" = "Amber-App-Release/1"
                "Cache-Control" = "no-cache"
            } -Uri ($Url + "?verify=" + [Guid]::NewGuid().ToString("N")) -OutFile $Destination
            return
        } catch {
            $lastError = $_
            if ($attempt -lt 5) { Start-Sleep -Seconds 2 }
        }
    }
    throw "公开安装包下载失败: $($lastError.Exception.Message)"
}

function Verify-PublicRelease {
    param(
        [Parameter(Mandatory = $true)]$Settings,
        [Parameter(Mandatory = $true)][string]$TargetVersion,
        [Parameter(Mandatory = $true)][string]$ExpectedBuildId
    )
    $repository = [string]$Settings.repository
    $channel = [string]$Settings.channel
    $package = [string]$Settings.npmPackage
    $tag = "v$TargetVersion"
    $installerName = "Amber-Setup-$TargetVersion.exe"
    $releaseUrl = "https://api.github.com/repos/$repository/releases/tags/$([Uri]::EscapeDataString($tag))"
    $release = Invoke-JsonWithRetry $releaseUrl {
        param($value)
        if ($value.draft -or [string]$value.tag_name -ne $tag) { throw "Release 尚未公开" }
        if (($channel -eq "beta") -ne [bool]$value.prerelease) { throw "预发布状态与频道不一致" }
        $names = @($value.assets | ForEach-Object { [string]$_.name })
        if ($installerName -notin $names -or "amber-update.json" -notin $names) {
            throw "Release 资产不完整"
        }
    } "GitHub Release"

    $manifestUrl = "https://github.com/$repository/releases/download/$tag/amber-update.json"
    $manifest = Invoke-JsonWithRetry $manifestUrl {
        param($value)
        if ([string]$value.repository -ne $repository -or [string]$value.channel -ne $channel) {
            throw "版本清单目标不一致"
        }
        if (
            ([string]$value.release.version) -ne $TargetVersion -or
            ([string]$value.release.tag) -ne $tag -or
            ([string]$value.release.installer.name) -ne $installerName
        ) {
            throw "版本清单身份不一致"
        }
        if (
            ([string]$value.release.installer.npm.package) -ne $package -or
            ([string]$value.release.installer.npm.version) -ne $TargetVersion
        ) {
            throw "版本清单 npm 分发不一致"
        }
    } "GitHub 版本清单"

    $expectedHash = ([string]$manifest.release.installer.sha256).ToLowerInvariant()
    $expectedSize = [long]$manifest.release.installer.size
    if ($expectedHash -notmatch '^[0-9a-f]{64}$' -or $expectedSize -le 0) {
        throw "版本清单中的安装包哈希或大小无效"
    }
    $asset = $release.assets | Where-Object { $_.name -eq $installerName } | Select-Object -First 1
    if ([long]$asset.size -ne $expectedSize) { throw "GitHub 资产大小与清单不一致" }

    $feedUrl = "https://github.com/$repository/releases/download/amber-$channel-feed/amber-feed.json"
    $null = Invoke-JsonWithRetry $feedUrl {
        param($value)
        if (
            ([string]$value.latest.version) -ne $TargetVersion -or
            ([string]$value.latest.tag) -ne $tag -or
            ([string]$value.latest.installer.sha256).ToLowerInvariant() -ne $expectedHash
        ) {
            throw "频道 feed 尚未指向当前版本"
        }
    } "频道 feed"

    $npmManifestUrl = "https://unpkg.com/$package@$TargetVersion/manifest.json"
    $null = Invoke-JsonWithRetry $npmManifestUrl {
        param($value)
        if (
            ([string]$value.version) -ne $TargetVersion -or
            ([string]$value.build_id) -ne $ExpectedBuildId -or
            ([string]$value.sha256).ToLowerInvariant() -ne $expectedHash -or
            ([long]$value.size) -ne $expectedSize
        ) {
            throw "npm 公开清单与 GitHub 版本不一致"
        }
    } "npm 公开清单"

    $verifyDirectory = Join-Path $script:Root "release\verify"
    New-Item -ItemType Directory -Force -Path $verifyDirectory | Out-Null
    $downloadPath = Join-Path $verifyDirectory $installerName
    $reuseDownload = $false
    if (Test-Path -LiteralPath $downloadPath) {
        $cached = Get-Item -LiteralPath $downloadPath
        if ($cached.Length -eq $expectedSize) {
            $cachedHash = (Get-FileHash -LiteralPath $downloadPath -Algorithm SHA256).Hash.ToLowerInvariant()
            $reuseDownload = $cachedHash -eq $expectedHash
        }
    }
    if ($reuseDownload) {
        Write-Host "复用已通过公开清单校验的安装包: $downloadPath"
    } else {
        Download-WithRetry `
            "https://github.com/$repository/releases/download/$tag/$installerName" $downloadPath
    }
    $download = Get-Item -LiteralPath $downloadPath
    $downloadHash = (Get-FileHash -LiteralPath $downloadPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($download.Length -ne $expectedSize -or $downloadHash -ne $expectedHash) {
        throw "公开下载的安装包与发布清单不一致"
    }
    return [pscustomobject]@{
        InstallerPath = $downloadPath
        Sha256 = $expectedHash
        Size = $expectedSize
        ReleaseUrl = [string]$release.html_url
    }
}

function Invoke-InstallVerification {
    param(
        [Parameter(Mandatory = $true)][string]$InstallerPath,
        [Parameter(Mandatory = $true)][string]$TargetVersion,
        [Parameter(Mandatory = $true)][string]$ExpectedBuildId,
        [Parameter(Mandatory = $true)][string[]]$KnownPaths
    )
    $installedExe = Join-Path $env:LOCALAPPDATA "Programs\Amber\Amber.exe"
    Stop-KnownAmberProcesses $KnownPaths
    $logOffset = Get-LogLength
    $installerLog = Join-Path (Split-Path -Parent $InstallerPath) "install-$TargetVersion.log"
    if (Test-Path -LiteralPath $installerLog) { Remove-Item -LiteralPath $installerLog -Force }
    $arguments = @(
        "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
        "/UPDATE=1", "/LOG=$installerLog"
    )
    $process = Start-Process -FilePath $InstallerPath -ArgumentList $arguments -PassThru
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) { throw "安装程序失败（退出码 $($process.ExitCode)）" }
    if (-not (Test-Path -LiteralPath $installedExe)) { throw "安装后未找到 $installedExe" }

    $identityPath = Join-Path (Split-Path -Parent $installedExe) "build-info.json"
    $identity = Get-Content -LiteralPath $identityPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if (
        ([string]$identity.version) -ne $TargetVersion -or
        ([string]$identity.build_id) -ne $ExpectedBuildId -or
        [bool]$identity.dirty
    ) {
        throw "安装后的构建身份不一致"
    }
    $productVersion = (Get-Item -LiteralPath $installedExe).VersionInfo.ProductVersion
    if ($productVersion -ne $TargetVersion) { throw "安装后 EXE ProductVersion 不一致: $productVersion" }
    $running = Wait-AmberHealthy $installedExe $ExpectedBuildId $logOffset

    $uninstall = Get-ItemProperty -LiteralPath $script:UninstallRegistryPath `
        -ErrorAction SilentlyContinue
    if (
        $null -eq $uninstall -or
        ([string]$uninstall.DisplayVersion) -ne $TargetVersion -or
        -not (Test-SamePath ([string]$uninstall.InstallLocation) (Split-Path -Parent $installedExe))
    ) {
        throw "Amber 卸载注册信息未记录目标版本"
    }
    return [pscustomobject]@{
        ExecutablePath = $installedExe
        ProcessId = [int]$running.ProcessId
        ProductVersion = $productVersion
        BuildCommit = [string]$identity.commit
        InstallerLog = $installerLog
        ApplicationLog = $script:LogPath
    }
}

function Invoke-ScriptSelfTest {
    if ((Get-NextVersion "0.1.1-beta.27" "beta") -ne "0.1.1-beta.28") {
        throw "beta 版本递增自检失败"
    }
    if ((Get-NextVersion "1.2.3-beta.4" "stable") -ne "1.2.3") {
        throw "stable 版本递增自检失败"
    }
    if ((Compare-SemVersion "1.0.0-beta.10" "1.0.0-beta.9") -le 0) {
        throw "SemVer 比较自检失败"
    }
    if ((Get-BuildCommitFromBuildId "1.2.3+gAbCdEf123456") -ne "abcdef123456") {
        throw "构建 commit 提取自检失败"
    }
    if (-not (Test-SamePath $script:Root (Join-Path $script:Root "."))) {
        throw "路径边界自检失败"
    }
    $logFixture = Join-Path ([IO.Path]::GetTempPath()) "amber-release-log-$([Guid]::NewGuid().ToString('N')).txt"
    [IO.File]::WriteAllText($logFixture, "shared-log-marker", [Text.UTF8Encoding]::new($false))
    $writer = [IO.File]::Open(
        $logFixture, [IO.FileMode]::Open, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)
    try {
        if ((Read-SharedText $logFixture) -ne "shared-log-marker") {
            throw "运行中日志共享读取自检失败"
        }
    } finally {
        $writer.Dispose()
        Remove-Item -LiteralPath $logFixture -Force
    }
    Write-Host "Amber 应用发布脚本自检通过" -ForegroundColor Green
}

Set-Location $script:Root
if ($SelfTest) {
    Invoke-ScriptSelfTest
    exit 0
}

foreach ($tool in @("git", "uv", "dotnet", "npm", "pwsh")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "缺少发布工具: $tool" }
}
if (Get-TrackedStatus) { throw "已跟踪文件存在未提交改动，禁止发布" }

$settings = Read-Settings
$currentVersion = Get-ProjectVersion
$currentTag = "v$currentVersion"
$currentRelease = Get-PublicRelease ([string]$settings.repository) $currentTag
$subjects = @(Get-UnreleasedSubjects $currentVersion)
$state = Read-State
$verifyExisting = $false
$needsVersionCommit = $false

if ($Version) {
    Assert-SemVersion $Version
    if ((Compare-SemVersion $Version $currentVersion) -lt 0) {
        throw "目标版本 $Version 低于源码版本 $currentVersion"
    }
    if ($Version -eq $currentVersion -and $null -ne $currentRelease) {
        if ($null -ne $state -and $state.version -eq $Version -and $state.phase -ne "completed") {
            $verifyExisting = $true
        } else {
            throw "Release $currentTag 已存在且没有未完成的本地发布状态"
        }
    } elseif ($Version -ne $currentVersion) {
        $needsVersionCommit = $true
    }
    $targetVersion = $Version
} elseif (
    $null -ne $currentRelease -and
    $null -ne $state -and
    $state.version -eq $currentVersion -and
    $state.phase -ne "completed"
) {
    $targetVersion = $currentVersion
    $verifyExisting = $true
} elseif ($null -eq $currentRelease) {
    $targetVersion = $currentVersion
} elseif ($subjects.Count -gt 0) {
    $targetVersion = Get-NextVersion $currentVersion ([string]$settings.channel)
    $needsVersionCommit = $true
} else {
    throw "当前版本 $currentVersion 已发布，且没有可发布的新提交"
}

$targetTag = "v$targetVersion"
if ($needsVersionCommit -and $null -ne (Get-PublicRelease ([string]$settings.repository) $targetTag)) {
    throw "目标 Release 已存在: $targetTag"
}
Write-Host "发布计划: $currentVersion -> $targetVersion, channel=$($settings.channel), verifyOnly=$verifyExisting"
if (-not $Publish) {
    Write-Host "仅完成只读计划；实际发布请增加 -Publish" -ForegroundColor Yellow
    exit 0
}

Write-ReleaseStep "构建并检查发布管理器"
$pwsh = (Get-Command pwsh).Source
Invoke-NativeChecked $pwsh @(
    "-NoLogo", "-NoProfile", "-File",
    (Join-Path $script:Root "tools\Amber.ReleaseManager\build.ps1")
) "发布管理器构建"
Invoke-NativeChecked $pwsh @(
    "-NoLogo", "-NoProfile", "-File",
    (Join-Path $script:Root "tools\Amber.ReleaseManager\test.ps1")
) "发布管理器测试"
$managerDll = Join-Path $script:Root "tools\Amber.ReleaseManager\publish\Amber.ReleaseManager.dll"
$preflightPath = Join-Path $script:Root ".build-cache\app-release-preflight.json"
Invoke-NativeChecked "dotnet" @(
    $managerDll, "--release-preflight", "--output", $preflightPath
) "GitHub 发布预检"
$preflight = Get-Content -LiteralPath $preflightPath -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $preflight.success) { throw "GitHub 发布预检失败: $($preflight.error)" }
if (-not (Test-SamePath ([string]$preflight.details.projectDirectory) $script:Root)) {
    throw "发布预检返回了其他项目目录"
}
$npmIdentity = Get-NativeText "npm" @("whoami", "--registry", "https://registry.npmjs.org/") "npm 身份预检"
Write-Host "远端预检通过: GitHub=$($preflight.repository), npm=$npmIdentity"

if (-not $verifyExisting) {
    $signed = [bool]$preflight.details.signingConfigured
    if ($NotesFile) {
        $notes = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $NotesFile).Path)
    } elseif ($null -ne $state -and $state.version -eq $targetVersion -and $state.notes) {
        $notes = [string]$state.notes
    } else {
        $notes = New-ReleaseNotes $targetVersion $subjects $signed
    }
    $state = [pscustomobject]@{
        schema = 1
        version = $targetVersion
        tag = $targetTag
        phase = "prepared"
        notes = $notes
        sourceCommit = (Get-NativeText "git" @("rev-parse", "HEAD") "Git commit 读取")
        updatedAt = [DateTimeOffset]::UtcNow.ToString("O")
    }
    Save-State $state

    if ($needsVersionCommit) {
        Write-ReleaseStep "更新并提交版本号 $targetVersion"
        $projectPath = Join-Path $script:Root "pyproject.toml"
        $lockPath = Join-Path $script:Root "uv.lock"
        $originalProject = [IO.File]::ReadAllBytes($projectPath)
        $originalLock = [IO.File]::ReadAllBytes($lockPath)
        $versionCommitted = $false
        try {
            Set-ProjectVersion $targetVersion
            Invoke-NativeChecked "uv" @("lock") "uv.lock 更新"
            if ((Get-ProjectVersion) -ne $targetVersion) { throw "源码版本更新失败" }
            $changed = @((Get-NativeText "git" @("diff", "--name-only") "版本变更检查") -split "`r?`n")
            $unexpected = @($changed | Where-Object { $_ -and $_ -notin @("pyproject.toml", "uv.lock") })
            if ($unexpected.Count -gt 0) {
                throw "版本更新产生了意外文件改动: $($unexpected -join ', ')"
            }
            Invoke-NativeChecked "uv" @(
                "run", "python", "-m", "unittest", "test_app_info.py",
                "test_app_logging.py", "test_build_scripts.py", "-v"
            ) "版本相关测试"
            Invoke-NativeChecked "git" @("diff", "--check") "版本差异检查"
            Invoke-NativeChecked "git" @("add", "--", "pyproject.toml", "uv.lock") "暂存版本文件"
            Invoke-NativeChecked "git" @(
                "commit", "-m", "chore(release): bump version to $targetVersion"
            ) "版本提交"
            $versionCommitted = $true
        } finally {
            if (-not $versionCommitted) {
                [IO.File]::WriteAllBytes($projectPath, $originalProject)
                [IO.File]::WriteAllBytes($lockPath, $originalLock)
            }
        }
    }

    Write-ReleaseStep "运行完整 Python 测试"
    Invoke-NativeChecked "uv" @("run", "python", "-m", "unittest", "discover", "-v") "Python 测试"
    if (Get-TrackedStatus) { throw "测试后已跟踪文件变脏，禁止继续发布" }

    Write-ReleaseStep "运行前端单元测试"
    Push-Location (Join-Path $script:Root "frontend")
    try {
        if (Get-Command pnpm -ErrorAction SilentlyContinue) {
            Invoke-NativeChecked "pnpm" @("run", "test") "前端测试"
        } else {
            Invoke-NativeChecked "npm" @("run", "test") "前端测试"
        }
    } finally {
        Pop-Location
    }
    if (Get-TrackedStatus) { throw "前端测试后已跟踪文件变脏，禁止继续发布" }

    $distExe = Join-Path $script:Root "dist\Amber.exe"
    $installedExe = Join-Path $env:LOCALAPPDATA "Programs\Amber\Amber.exe"
    $knownPaths = @($distExe, $installedExe)
    Write-ReleaseStep "终止已确认身份的旧 Amber 进程"
    Stop-KnownAmberProcesses $knownPaths

    Write-ReleaseStep "全量构建 Windows 安装包"
    $env:AMBER_GITHUB_REPOSITORY = [string]$settings.repository
    $env:AMBER_UPDATE_CHANNEL = [string]$settings.channel
    $env:AMBER_UPDATE_NPM_PACKAGE = [string]$settings.npmPackage
    $env:AMBER_UPDATE_POLL_SECONDS = [string]$settings.pollSeconds
    $env:AMBER_UPDATE_MIRRORS = [string]$settings.mirrors
    $buildArguments = @(
        "-NoLogo", "-NoProfile", "-File", (Join-Path $script:Root "build.ps1"),
        "-Clean", "-CheckTypes", "-Installer"
    )
    if (-not [string]::IsNullOrWhiteSpace([string]$settings.signerThumbprint)) {
        $env:AMBER_SIGN_CERT_SHA1 = [string]$settings.signerThumbprint
        $buildArguments += "-RequireSigning"
    } else {
        Remove-Item Env:AMBER_SIGN_CERT_SHA1 -ErrorAction SilentlyContinue
    }
    Invoke-NativeChecked $pwsh $buildArguments "Amber 全量构建"

    $head = Get-NativeText "git" @("rev-parse", "--short=12", "HEAD") "构建 commit 读取"
    $identityPath = Join-Path $script:Root "dist\build-info.json"
    $identity = Get-Content -LiteralPath $identityPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if (
        ([string]$identity.version) -ne $targetVersion -or
        ([string]$identity.commit) -ne $head -or
        [bool]$identity.dirty -or
        ([string]$identity.update_repository) -ne ([string]$settings.repository) -or
        ([string]$identity.update_channel) -ne ([string]$settings.channel) -or
        ([string]$identity.update_npm_package) -ne ([string]$settings.npmPackage)
    ) {
        throw "构建身份与发布计划不一致"
    }
    $expectedBuildId = [string]$identity.build_id
    $installerPath = Join-Path $script:Root "release\Amber-Setup-$targetVersion.exe"
    if (-not (Test-Path -LiteralPath $installerPath)) { throw "全量构建未生成安装包" }
    [IO.File]::WriteAllText(
        (Join-Path $script:Root "release\notes-$targetVersion.md"),
        $notes,
        [Text.UTF8Encoding]::new($false))

    Write-ReleaseStep "启动当前构建并检查身份与日志"
    $logOffset = Get-LogLength
    $builtProcess = Start-Process -FilePath $distExe -WorkingDirectory (Split-Path $distExe) -PassThru
    $null = Wait-AmberHealthy $distExe $expectedBuildId $logOffset $builtProcess.Id
    Stop-KnownAmberProcesses $knownPaths

    $state.phase = "built"
    $state | Add-Member -NotePropertyName buildId -NotePropertyValue $expectedBuildId -Force
    $state.updatedAt = [DateTimeOffset]::UtcNow.ToString("O")
    Save-State $state
    Write-ReleaseStep "发布 npm、GitHub Release 与频道 feed"
    $publishResultPath = Join-Path $script:Root "release\publish-result-$targetVersion.json"
    $state.phase = "publishing"
    Save-State $state
    Invoke-NativeChecked "dotnet" @(
        $managerDll, "--publish-current", "--output", $publishResultPath
    ) "应用版本发布"
    $publishResult = Get-Content -LiteralPath $publishResultPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $publishResult.success) { throw "应用版本发布失败: $($publishResult.error)" }
    $state.phase = "published"
    $state.updatedAt = [DateTimeOffset]::UtcNow.ToString("O")
    Save-State $state
} else {
    $expectedBuildId = ""
    $state = Read-State
    if (
        $null -ne $state -and
        $state.version -eq $targetVersion -and
        $state.PSObject.Properties.Name -contains "buildId" -and
        $state.buildId
    ) {
        $expectedBuildId = [string]$state.buildId
    }
    if (-not $expectedBuildId) {
        $npmManifest = Invoke-RestMethod -Headers @{ "User-Agent" = "Amber-App-Release/1" } `
            -Uri "https://unpkg.com/$($settings.npmPackage)@$targetVersion/manifest.json"
        $expectedBuildId = [string]$npmManifest.build_id
    }
}

if ($null -ne $state) {
    $state | Add-Member -NotePropertyName buildId -NotePropertyValue $expectedBuildId -Force
    Save-State $state
}
Write-ReleaseStep "从公开网络验证并下载正式安装包"
$public = Verify-PublicRelease $settings $targetVersion $expectedBuildId

$installResult = $null
if (-not $SkipInstallVerification) {
    Write-ReleaseStep "安装公开下载版本并验证实际启动"
    $knownPaths = @(
        (Join-Path $script:Root "dist\Amber.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Amber\Amber.exe")
    )
    $installResult = Invoke-InstallVerification `
        $public.InstallerPath $targetVersion $expectedBuildId $knownPaths
}

if (Get-TrackedStatus) { throw "发布完成后已跟踪文件存在未提交改动" }
$buildCommit = if ($null -ne $installResult) {
    [string]$installResult.BuildCommit
} else {
    Get-BuildCommitFromBuildId $expectedBuildId
}
$summary = [ordered]@{
    schema = 1
    success = $true
    version = $targetVersion
    tag = $targetTag
    channel = [string]$settings.channel
    repository = [string]$settings.repository
    commit = $buildCommit
    buildId = $expectedBuildId
    releaseUrl = $public.ReleaseUrl
    sha256 = $public.Sha256
    size = $public.Size
    publicDownloadVerified = $true
    installVerified = ($null -ne $installResult)
    installedExecutable = if ($null -ne $installResult) { $installResult.ExecutablePath } else { "" }
    runningProcessId = if ($null -ne $installResult) { $installResult.ProcessId } else { 0 }
    completedAt = [DateTimeOffset]::UtcNow.ToString("O")
}
$summaryPath = Join-Path $script:Root "release\publish-summary-$targetVersion.json"
[IO.File]::WriteAllText(
    $summaryPath,
    ($summary | ConvertTo-Json -Depth 6) + [Environment]::NewLine,
    [Text.UTF8Encoding]::new($false))
if ($null -ne $state) {
    $state.phase = "completed"
    $state.updatedAt = [DateTimeOffset]::UtcNow.ToString("O")
    Save-State $state
}

Write-Host ""
Write-Host "发布完成: $targetTag" -ForegroundColor Green
Write-Host "Release: $($public.ReleaseUrl)"
Write-Host "SHA-256: $($public.Sha256)"
Write-Host "验证报告: $summaryPath"
