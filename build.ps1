# Amber 一键构建：前端 -> PYD -> Nuitka 目录版
#
# 默认增量/fast 模式（比全量快很多）：
#   - 前端：vite build（跳过 vue-tsc），dist 未过期则跳过
#   - PYD：仅重编译有改动的模块
#   - Nuitka：复用 C 编译缓存（Nuitka cache），仅重做必要编译
#
# 全量/发布构建：build.bat -Clean  或  .\build.ps1 -Clean
# 仅打包（前端+PYD 已就绪）：     .\build.ps1 -SkipFrontend -SkipPyd
# 发布前类型检查：               .\build.ps1 -Clean -CheckTypes
# 生成 Windows 安装器：          .\build.ps1 -Installer
param(
    [switch]$Clean,
    [switch]$SkipFrontend,
    [switch]$SkipPyd,
    [switch]$SkipPack,
    [switch]$CheckTypes,
    [switch]$Installer,
    [switch]$SkipInstaller,
    [switch]$RequireSigning
)

$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
if ($PSVersionTable.PSVersion.Major -lt 6) {
    chcp 65001 | Out-Null
}
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$CacheDir = Join-Path $Root ".build-cache"
$StepWatch = [System.Diagnostics.Stopwatch]::new()
$BuildInstaller = (-not $SkipPack) -and (-not $SkipInstaller) -and ($Installer -or $Clean)
if ($Installer -and $SkipInstaller) {
    throw "-Installer 与 -SkipInstaller 不能同时使用"
}
if ($Installer -and $SkipPack) {
    throw "生成安装器需要先完成 Nuitka 打包，不能同时使用 -SkipPack"
}
if ($RequireSigning -and -not $BuildInstaller) {
    throw "-RequireSigning 仅能用于安装器构建"
}
$TotalSteps = if ($BuildInstaller) { 4 } else { 3 }

function Write-Step($msg) {
    Write-Host ""
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host $msg -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Cyan
    $script:StepWatch.Restart()
}

function Write-StepDone([string]$label = "完成") {
    $sec = [math]::Round($script:StepWatch.Elapsed.TotalSeconds, 1)
    Write-Host "  -> $label (${sec}s)" -ForegroundColor DarkGray
}

function Invoke-NativeChecked {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [string[]]$Arguments = @(),
        [string]$Label = $Executable
    )

    & $Executable @Arguments | Out-Host
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw "$Label 失败（退出码 $exitCode）"
    }
}

function Find-InnoCompiler {
    $command = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    throw "未找到 Inno Setup 6。请安装 JRSoftware.InnoSetup 后重试"
}

function Find-SignTool {
    $command = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $kitsRoot = "C:\Program Files (x86)\Windows Kits\10\bin"
    if (-not (Test-Path $kitsRoot)) { return $null }
    return Get-ChildItem $kitsRoot -Recurse -File -Filter signtool.exe -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match '\\x64\\signtool\.exe$' } |
        Sort-Object FullName -Descending |
        Select-Object -First 1 -ExpandProperty FullName
}

function Test-MicrosoftSignedFile([string]$FilePath) {
    if (-not (Test-Path -LiteralPath $FilePath)) { return $false }
    $signature = Get-AuthenticodeSignature -LiteralPath $FilePath
    return (
        $signature.Status -eq [System.Management.Automation.SignatureStatus]::Valid -and
        $signature.SignerCertificate -and
        $signature.SignerCertificate.Subject -match 'CN=Microsoft Corporation(?:,|$)'
    )
}

function Ensure-WebView2Bootstrapper {
    $prereqDir = Join-Path $Root "build\prereqs"
    $target = Join-Path $prereqDir "MicrosoftEdgeWebview2Setup.exe"
    if (Test-MicrosoftSignedFile -FilePath $target) { return $target }

    New-Item -ItemType Directory -Force -Path $prereqDir | Out-Null
    $download = "$target.download"
    if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download -Force }
    try {
        $downloadParams = @{
            Uri = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
            OutFile = $download
            MaximumRedirection = 10
            ErrorAction = "Stop"
        }
        Invoke-WebRequest @downloadParams
        $file = Get-Item -LiteralPath $download
        if ($file.Length -lt 100KB -or $file.Length -gt 10MB) {
            throw "WebView2 Bootstrapper 文件大小异常: $($file.Length)"
        }
        if (-not (Test-MicrosoftSignedFile -FilePath $download)) {
            throw "WebView2 Bootstrapper 的 Microsoft Authenticode 签名无效"
        }
        if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Force }
        Move-Item -LiteralPath $download -Destination $target
    } finally {
        if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download -Force }
    }
    $hash = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash
    Write-Host "[prereq] WebView2 Bootstrapper SHA256=$hash" -ForegroundColor DarkGray
    return $target
}

function Invoke-SignFile([string]$FilePath, [string]$SignTool, [string]$Thumbprint) {
    Invoke-NativeChecked -Executable $SignTool -Arguments @(
        "sign", "/sha1", $Thumbprint, "/fd", "SHA256",
        "/tr", "http://timestamp.digicert.com", "/td", "SHA256",
        "/v", $FilePath
    ) -Label "代码签名"
    Invoke-NativeChecked -Executable $SignTool -Arguments @(
        "verify", "/pa", "/all", "/v", $FilePath
    ) -Label "签名验证"
}

function ConvertTo-NumericVersion([string]$Version) {
    $parts = @(
        [regex]::Matches($Version, '\d+') |
            Select-Object -First 4 |
            ForEach-Object { [int]$_.Value }
    )
    while ($parts.Count -lt 4) { $parts += 0 }
    return ($parts -join '.')
}

function Invoke-InstallerBuild([string]$AppDist) {
    Write-Step "[4/$TotalSteps] Inno Setup Windows 安装器 (release/)"
    $buildInfoPath = Join-Path $Root "build\generated\build-info.json"
    if (-not (Test-Path $buildInfoPath)) { throw "未找到构建身份: $buildInfoPath" }
    $buildInfo = Get-Content -LiteralPath $buildInfoPath -Raw | ConvertFrom-Json
    $version = [string]$buildInfo.version
    $numericVersion = ConvertTo-NumericVersion $version
    $releaseDir = Join-Path $Root "release"
    if ($Clean -and (Test-Path $releaseDir)) {
        Remove-Item -LiteralPath $releaseDir -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null

    $thumbprint = ($env:AMBER_SIGN_CERT_SHA1 -replace '\s', '').ToUpperInvariant()
    $signTool = Find-SignTool
    if ($thumbprint -and $thumbprint -notmatch '^[0-9A-F]{40}$') {
        throw "AMBER_SIGN_CERT_SHA1 必须是 40 位证书 SHA-1 指纹"
    }
    if ($RequireSigning -and (-not $thumbprint -or -not $signTool)) {
        throw "发布签名必需，但未配置 AMBER_SIGN_CERT_SHA1 或未找到 signtool.exe"
    }

    $appExe = Join-Path $AppDist "Amber.exe"
    if ($thumbprint) {
        if (-not $signTool) { throw "已配置签名证书，但未找到 signtool.exe" }
        Invoke-SignFile -FilePath $appExe -SignTool $signTool -Thumbprint $thumbprint
    } else {
        Write-Warning "未配置 AMBER_SIGN_CERT_SHA1，本次生成未签名开发安装包"
    }

    $iscc = Find-InnoCompiler
    $webview2Bootstrapper = Ensure-WebView2Bootstrapper
    $outputName = "Amber-Setup-$version"
    $isccArgs = @(
        "/Qp",
        "/DAppVersion=$version",
        "/DAppNumericVersion=$numericVersion",
        "/DSourceDir=$AppDist",
        "/DOutputDir=$releaseDir",
        "/DAppIcon=$(Join-Path $Root 'assets\amber.ico')",
        "/DWebView2Bootstrapper=$webview2Bootstrapper",
        "/DOutputName=$outputName"
    )
    if ($thumbprint) {
        $signDefinition = '$q' + $signTool + '$q sign /sha1 ' + $thumbprint +
            ' /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /v $f'
        $isccArgs += "/DEnableSigning=1"
        $isccArgs += "/SAmberSign=$signDefinition"
    }
    $isccArgs += (Join-Path $Root "installer\amber.iss")
    Invoke-NativeChecked -Executable $iscc -Arguments $isccArgs -Label "Inno Setup 编译"

    $installerPath = Join-Path $releaseDir "$outputName.exe"
    if (-not (Test-Path $installerPath)) { throw "未生成安装器: $installerPath" }
    if ($thumbprint) {
        Invoke-NativeChecked -Executable $signTool -Arguments @(
            "verify", "/pa", "/all", "/v", $installerPath
        ) -Label "安装器签名验证"
    }
    Write-StepDone "Windows 安装器"
    return $installerPath
}

function Test-FrontendUpToDate {
    $distIndex = Join-Path $Root "frontend\dist\index.html"
    if (-not (Test-Path $distIndex)) { return $false }

    $distTime = (Get-Item $distIndex).LastWriteTimeUtc
    # auto-import 插件会在构建时改写这些文件，不能算作「源码变更」
    $ignoreNames = @(
        "auto-imports.d.ts",
        ".eslintrc-auto-import.json"
    )

    $watchPaths = @(
        (Join-Path $Root "frontend\src"),
        (Join-Path $Root "frontend\public"),
        (Join-Path $Root "frontend\index.html"),
        (Join-Path $Root "frontend\vite.config.ts"),
        (Join-Path $Root "frontend\uno.config.ts"),
        (Join-Path $Root "frontend\tsconfig.json"),
        (Join-Path $Root "frontend\tsconfig.node.json"),
        (Join-Path $Root "frontend\package.json"),
        (Join-Path $Root "frontend\pnpm-lock.yaml"),
        (Join-Path $Root "frontend\package-lock.json")
    )

    foreach ($path in $watchPaths) {
        if (-not (Test-Path $path)) { continue }
        $items = if ((Get-Item $path).PSIsContainer) {
            Get-ChildItem $path -Recurse -File -ErrorAction SilentlyContinue
        } else {
            @(Get-Item $path)
        }
        foreach ($item in $items) {
            if ($ignoreNames -contains $item.Name) { continue }
            if ($item.LastWriteTimeUtc -gt $distTime) { return $false }
        }
    }
    return $true
}

function Invoke-FrontendBuild {
    Push-Location (Join-Path $Root "frontend")
    try {
        $scriptName = if ($CheckTypes -or $Clean) { "build" } else { "build:fast" }
        if (Get-Command pnpm -ErrorAction SilentlyContinue) {
            Invoke-NativeChecked -Executable "pnpm" -Arguments @("run", $scriptName) -Label "前端构建"
        } elseif (Get-Command npm -ErrorAction SilentlyContinue) {
            Invoke-NativeChecked -Executable "npm" -Arguments @("run", $scriptName) -Label "前端构建"
        } else {
            throw "未找到 pnpm 或 npm，请先安装 Node.js 包管理器"
        }
    } finally {
        Pop-Location
    }
}

function Clear-ReleaseDist {
    $distDir = Join-Path $Root "dist"
    if (Test-Path $distDir) {
        Remove-Item -LiteralPath $distDir -Recurse -Force
    }
}

function Ensure-BuildDeps {
    $stamp = Join-Path $CacheDir "uv-sync-build"
    $inputs = @(
        (Join-Path $Root "pyproject.toml"),
        (Join-Path $Root "uv.lock")
    )

    $needSync = $Clean.IsPresent
    if (-not $needSync) {
        if (-not (Test-Path $stamp)) {
            $needSync = $true
        } else {
            $stampTime = (Get-Item $stamp).LastWriteTimeUtc
            foreach ($inp in $inputs) {
                if (-not (Test-Path $inp)) { continue }
                if ((Get-Item $inp).LastWriteTimeUtc -gt $stampTime) {
                    $needSync = $true
                    break
                }
            }
        }
    }

    if ($needSync) {
        Invoke-NativeChecked -Executable "uv" -Arguments @("sync", "--group", "build") -Label "构建依赖同步"
        New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null
        New-Item -ItemType File -Force -Path $stamp | Out-Null
    } else {
        Write-Host "[build] 跳过 uv sync（依赖未变化）" -ForegroundColor DarkGray
    }
}

Set-Location $Root
$TotalWatch = [System.Diagnostics.Stopwatch]::StartNew()

Invoke-NativeChecked -Executable "uv" -Arguments @(
    "run", "python", "scripts/render_brand_assets.py"
) -Label "品牌资产生成"

if ($Clean) {
    Write-Host "[build] 全量构建模式 (-Clean)" -ForegroundColor Yellow
} else {
    Write-Host "[build] 增量/fast 模式（发布请用 -Clean -CheckTypes）" -ForegroundColor DarkGray
}

if (-not $SkipFrontend) {
    Write-Step "[1/$TotalSteps] 构建前端 (frontend/dist)"
    if (-not $Clean -and (Test-FrontendUpToDate)) {
        Write-Host "[build] 跳过前端构建（dist 已是最新）" -ForegroundColor DarkGray
        Write-StepDone "跳过"
    } else {
        Invoke-FrontendBuild
        Write-StepDone "前端"
    }
} else {
    Write-Host "[build] 跳过前端构建 (-SkipFrontend)" -ForegroundColor DarkGray
}

if (-not $SkipPyd) {
    Write-Step "[2/$TotalSteps] 编译核心业务为 PYD (build/staging)"
    Ensure-BuildDeps
    $pydArgs = @("scripts/compile_pyd.py")
    if ($Clean) { $pydArgs += "--force" }
    Invoke-NativeChecked -Executable "uv" -Arguments (@("run", "python") + $pydArgs) -Label "PYD 编译"
    Write-StepDone "PYD"
} else {
    Write-Host "[build] 跳过 PYD 编译 (-SkipPyd)" -ForegroundColor DarkGray
}

if (-not $SkipPack) {
    Write-Step "[3/$TotalSteps] Nuitka 目录版打包 (dist/)"
    $NuitkaDistRoot = Join-Path $Root "build\_nuitka_dist"
    $AppDist = Join-Path $Root "dist"
    $NuitkaBundle = Join-Path $NuitkaDistRoot "main.dist"

    if ($Clean) {
        Clear-ReleaseDist
        if (Test-Path $NuitkaDistRoot) {
            Remove-Item -LiteralPath $NuitkaDistRoot -Recurse -Force
        }
    }
    if (Test-Path $NuitkaBundle) {
        Remove-Item -LiteralPath $NuitkaBundle -Recurse -Force
    }

    Invoke-NativeChecked -Executable "uv" -Arguments @(
        "run", "python", "scripts/generate_build_metadata.py"
    ) -Label "构建身份生成"
    Invoke-NativeChecked -Executable "uv" -Arguments @(
        "run", "python", "scripts/generate_third_party_notices.py"
    ) -Label "第三方依赖声明生成"

    Invoke-NativeChecked -Executable "uv" -Arguments @(
        "run", "python", "scripts/build_nuitka.py"
    ) -Label "Nuitka 打包"
    Invoke-NativeChecked -Executable "uv" -Arguments @(
        "run", "python", "scripts/flatten_dist.py",
        "--source", $NuitkaBundle, "--dest", $AppDist
    ) -Label "展平构建产物"
    if (-not (Test-Path (Join-Path $AppDist "Amber.exe"))) {
        throw "构建完成后未找到 dist\Amber.exe"
    }
    $notices = Join-Path $Root "build\generated\THIRD_PARTY_NOTICES.txt"
    if (-not (Test-Path $notices)) { throw "未生成第三方依赖声明: $notices" }
    Copy-Item -LiteralPath $notices -Destination (Join-Path $AppDist "THIRD_PARTY_NOTICES.txt") -Force
    Write-StepDone "打包"
} else {
    Write-Host "[build] 跳过 Nuitka 打包 (-SkipPack)" -ForegroundColor DarkGray
}

$InstallerPath = $null
if ($BuildInstaller) {
    $InstallerPath = Invoke-InstallerBuild -AppDist (Join-Path $Root "dist")
} elseif (-not $SkipPack) {
    Write-Host "[build] 跳过 Windows 安装器（使用 -Installer 或 -Clean 生成）" -ForegroundColor DarkGray
}

$totalSec = [math]::Round($TotalWatch.Elapsed.TotalSeconds, 1)
Write-Host ""
Write-Host "构建完成! (总耗时 ${totalSec}s)" -ForegroundColor Green
Write-Host "输出目录: $Root\dist" -ForegroundColor Green
Write-Host "启动程序: $Root\dist\Amber.exe" -ForegroundColor Green
if ($InstallerPath) {
    Write-Host "安装程序: $InstallerPath" -ForegroundColor Green
}
