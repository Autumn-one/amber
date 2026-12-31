#requires -Version 7.0

[CmdletBinding()]
param(
    [switch]$Publish
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$Repository = "Autumn-one/amber"
$ReleaseTag = "telemetry-latest"
$AssetNames = @(
    "amber-telemetry-linux-amd64",
    "amber-telemetry-linux-amd64.sha256",
    "amber-telemetry-linux-arm64",
    "amber-telemetry-linux-arm64.sha256",
    "amber-telemetry-windows-amd64.exe",
    "amber-telemetry-windows-amd64.exe.sha256",
    "amber-telemetry-install.sh",
    "amber-telemetry-install-windows-sync.ps1"
)

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory)] [string]$Command,
        [Parameter(Mandatory)] [string[]]$Arguments,
        [Parameter(Mandatory)] [string]$WorkingDirectory
    )

    Push-Location $WorkingDirectory
    try {
        & $Command @Arguments
        $exitCode = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ($exitCode -ne 0) {
        throw "$Command failed with exit code $exitCode"
    }
}

function Find-GitBash {
    $git = (Get-Command git -ErrorAction Stop).Source
    $gitRoot = Split-Path (Split-Path $git -Parent) -Parent
    $candidates = @(
        (Join-Path $gitRoot "bin\bash.exe"),
        "C:\Program Files\Git\bin\bash.exe",
        "C:\Program Files\Git\usr\bin\bash.exe"
    )
    $bash = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $bash) { throw "Git for Windows bash.exe is required" }
    return $bash
}

function Restore-ProcessEnvironment {
    param([string]$Name, [AllowNull()] [string]$Value)
    if ($null -eq $Value) {
        Remove-Item "Env:$Name" -ErrorAction SilentlyContinue
    } else {
        Set-Item "Env:$Name" $Value
    }
}

function Get-ArtifactContentType {
    param([string]$Name)
    if ($Name -match '\.(sha256|sh|ps1)$') { return "text/plain" }
    return "application/octet-stream"
}

function Test-ArtifactSet {
    param([string]$Directory)

    foreach ($name in $AssetNames) {
        $path = Join-Path $Directory $name
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            throw "Missing release asset: $path"
        }
        if ((Get-Item -LiteralPath $path).Length -eq 0) {
            throw "Empty release asset: $path"
        }
    }

    foreach ($binaryName in @(
        "amber-telemetry-linux-amd64",
        "amber-telemetry-linux-arm64",
        "amber-telemetry-windows-amd64.exe"
    )) {
        $binaryPath = Join-Path $Directory $binaryName
        $fields = (Get-Content -Raw -LiteralPath "$binaryPath.sha256").Trim() -split '\s+'
        $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $binaryPath).Hash.ToLowerInvariant()
        if ($fields.Count -ne 2 -or $fields[0] -ne $actual -or $fields[1] -ne $binaryName) {
            throw "Invalid checksum file for $binaryName"
        }
    }
}

function Replace-ReleaseAsset {
    param(
        [Parameter(Mandatory)] $GitHub,
        [Parameter(Mandatory)] [long]$ReleaseId,
        [Parameter(Mandatory)] [string]$CanonicalName,
        [Parameter(Mandatory)] [string]$Path
    )

    $release = $GitHub.GetReleaseAsync($ReleaseId).GetAwaiter().GetResult()
    $current = @($release.Assets | Where-Object {
        $_.Name.Equals($CanonicalName, [StringComparison]::OrdinalIgnoreCase)
    })
    if ($current.Count -gt 1) {
        throw "Release contains duplicate asset: $CanonicalName"
    }

    $nonce = [Guid]::NewGuid().ToString("N")
    $temporaryName = "$CanonicalName.$nonce.tmp"
    $backupName = "$CanonicalName.$nonce.old"
    $staged = $GitHub.UploadFileAsync(
        $ReleaseId,
        $Path,
        $temporaryName,
        (Get-ArtifactContentType $CanonicalName)
    ).GetAwaiter().GetResult()
    $previous = $current | Select-Object -First 1
    $previousRenamed = $false
    $stagedCanonical = $false

    try {
        if ($previous) {
            $null = $GitHub.RenameAssetAsync(
                $previous.Id, $backupName
            ).GetAwaiter().GetResult()
            $previousRenamed = $true
        }
        $replacement = $GitHub.RenameAssetAsync(
            $staged.Id, $CanonicalName
        ).GetAwaiter().GetResult()
        $stagedCanonical = $true
        if ($previous) {
            $null = $GitHub.DeleteAssetAsync($previous.Id).GetAwaiter().GetResult()
        }
        return $replacement
    } catch {
        $switchError = $_
        try {
            if ($stagedCanonical) {
                $null = $GitHub.RenameAssetAsync(
                    $staged.Id, $temporaryName
                ).GetAwaiter().GetResult()
            }
            if ($previousRenamed) {
                $null = $GitHub.RenameAssetAsync(
                    $previous.Id, $CanonicalName
                ).GetAwaiter().GetResult()
            }
            $null = $GitHub.DeleteAssetAsync($staged.Id).GetAwaiter().GetResult()
        } catch {
            throw "Asset switch and rollback failed for $CanonicalName`: $switchError; rollback: $_"
        }
        throw "Asset switch failed and was rolled back for $CanonicalName`: $switchError"
    }
}

function Get-PublicRelease {
    param([int]$Attempts = 5)
    $lastError = $null
    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        try {
            $nonce = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
            return Invoke-RestMethod -Headers @{
                "User-Agent" = "Amber-Telemetry-Public-Verify/1"
                "Cache-Control" = "no-cache"
            } -Uri "https://api.github.com/repos/$Repository/releases/tags/${ReleaseTag}?verify=$nonce"
        } catch {
            $lastError = $_
            if ($attempt -lt $Attempts) { Start-Sleep -Seconds 2 }
        }
    }
    throw "Public release did not become readable: $lastError"
}

function Download-PublicAsset {
    param([string]$Name, [string]$Destination)
    $base = "https://github.com/$Repository/releases/download/$ReleaseTag"
    $lastError = $null
    for ($attempt = 1; $attempt -le 5; $attempt++) {
        try {
            $nonce = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
            Invoke-WebRequest -UseBasicParsing -Headers @{ "Cache-Control" = "no-cache" } `
                -Uri "${base}/${Name}?verify=$nonce" -TimeoutSec 30 `
                -OutFile $Destination -ErrorAction Stop
            return
        } catch {
            $lastError = $_
            if ($attempt -lt 5) { Start-Sleep -Seconds 2 }
        }
    }
    throw "Public asset download failed for $Name`: $lastError"
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")).Path
$TelemetryRoot = Join-Path $RepoRoot "telemetry-server"
$ArtifactDirectory = Join-Path $TelemetryRoot "build\publish\telemetry-latest"
$VerificationDirectory = Join-Path $ArtifactDirectory "public-verification"

if ($Publish) {
    $trackedStatus = & git -C $RepoRoot status --porcelain --untracked-files=no
    if ($LASTEXITCODE -ne 0) { throw "Unable to read git status" }
    if ($trackedStatus) { throw "Publishing requires a clean tracked worktree" }
}

$retiredMatches = & git -C $RepoRoot grep -n -I `
    -e "Autumn-one/oneinstall" -e "DISTRIBUTION_REPO_TOKEN" -- telemetry-server
if ($LASTEXITCODE -eq 0) {
    throw "Retired distribution configuration remains:`n$retiredMatches"
}
if ($LASTEXITCODE -ne 1) { throw "Unable to audit retired distribution references" }

Invoke-NativeCommand "go" @("test", "./...") $TelemetryRoot
Invoke-NativeCommand "go" @("vet", "./...") $TelemetryRoot
Invoke-NativeCommand (Find-GitBash) @("-n", "install.sh") $TelemetryRoot
Invoke-NativeCommand "pwsh" @(
    "-NoLogo", "-NoProfile", "-File", "scripts\test-install-windows-sync.ps1"
) $TelemetryRoot

New-Item -ItemType Directory -Path $ArtifactDirectory -Force | Out-Null
$oldCgo = $env:CGO_ENABLED
$oldGoos = $env:GOOS
$oldGoarch = $env:GOARCH
try {
    $env:CGO_ENABLED = "0"
    foreach ($target in @(
        @{ Goos = "linux"; Goarch = "amd64"; Asset = "amber-telemetry-linux-amd64" },
        @{ Goos = "linux"; Goarch = "arm64"; Asset = "amber-telemetry-linux-arm64" },
        @{ Goos = "windows"; Goarch = "amd64"; Asset = "amber-telemetry-windows-amd64.exe" }
    )) {
        $env:GOOS = $target.Goos
        $env:GOARCH = $target.Goarch
        Invoke-NativeCommand "go" @(
            "build", "-trimpath", "-ldflags", "-s -w",
            "-o", (Join-Path $ArtifactDirectory $target.Asset), "."
        ) $TelemetryRoot
    }
} finally {
    Restore-ProcessEnvironment "CGO_ENABLED" $oldCgo
    Restore-ProcessEnvironment "GOOS" $oldGoos
    Restore-ProcessEnvironment "GOARCH" $oldGoarch
}

Copy-Item -LiteralPath (Join-Path $TelemetryRoot "install.sh") `
    -Destination (Join-Path $ArtifactDirectory "amber-telemetry-install.sh") -Force
Copy-Item -LiteralPath (Join-Path $TelemetryRoot "scripts\install-windows-sync.ps1") `
    -Destination (Join-Path $ArtifactDirectory "amber-telemetry-install-windows-sync.ps1") -Force

$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
foreach ($binaryName in @(
    "amber-telemetry-linux-amd64",
    "amber-telemetry-linux-arm64",
    "amber-telemetry-windows-amd64.exe"
)) {
    $binaryPath = Join-Path $ArtifactDirectory $binaryName
    $digest = (Get-FileHash -Algorithm SHA256 -LiteralPath $binaryPath).Hash.ToLowerInvariant()
    [System.IO.File]::WriteAllText(
        "$binaryPath.sha256", "$digest  $binaryName`n", $utf8NoBom
    )
}
Test-ArtifactSet $ArtifactDirectory

$artifactSummary = foreach ($name in $AssetNames) {
    $path = Join-Path $ArtifactDirectory $name
    [pscustomobject]@{
        Name = $name
        Size = (Get-Item -LiteralPath $path).Length
        SHA256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash.ToLowerInvariant()
    }
}
$artifactSummary | Format-Table -AutoSize

if (-not $Publish) {
    Write-Output "Local telemetry release validation complete. Re-run with -Publish only after explicit authorization."
    exit 0
}

$releaseManagerAssembly = Join-Path $RepoRoot `
    "tools\Amber.ReleaseManager\publish\Amber.ReleaseManager.dll"
if (-not (Test-Path -LiteralPath $releaseManagerAssembly)) {
    Invoke-NativeCommand "pwsh" @(
        "-NoLogo", "-NoProfile", "-File",
        (Join-Path $RepoRoot "tools\Amber.ReleaseManager\build.ps1")
    ) $RepoRoot
}
Add-Type -Path $releaseManagerAssembly
$settings = [Amber.ReleaseManager.SettingsStore]::Load()
if ($settings.Repository -ne $Repository) {
    throw "Release Manager repository must be $Repository"
}
$token = [Amber.ReleaseManager.CredentialStore]::Load()
if ([string]::IsNullOrWhiteSpace($token)) {
    throw "Windows Credential Manager does not contain Amber.ReleaseManager.GitHubToken"
}

$github = [Amber.ReleaseManager.GitHubReleaseService]::new($Repository, $token)
try {
    $repositoryInfo = $github.GetRepositoryAsync().GetAwaiter().GetResult()
    if ($repositoryInfo.IsPrivate -or $repositoryInfo.Permissions.Push -eq $false) {
        throw "Telemetry distribution repository must be public and writable"
    }

    $release = $github.GetReleaseByTagAsync($ReleaseTag).GetAwaiter().GetResult()
    if ($null -eq $release) {
        $release = $github.CreateReleaseAsync(
            $ReleaseTag,
            "Amber Telemetry",
            "SQLite telemetry service, device-focused web administration, automatic Windows sync, and one-command Linux installation.",
            $true,
            $true
        ).GetAwaiter().GetResult()
    }

    foreach ($name in $AssetNames) {
        $path = Join-Path $ArtifactDirectory $name
        $uploaded = Replace-ReleaseAsset $github $release.Id $name $path
        $expectedSize = (Get-Item -LiteralPath $path).Length
        if ($uploaded.Size -ne $expectedSize) {
            throw "Uploaded size mismatch for $name"
        }
        Write-Output "Published $name ($expectedSize bytes)"
    }

    $null = $github.UpdateReleaseAsync(
        $release.Id,
        "Amber Telemetry",
        "SQLite telemetry service, device-focused web administration, automatic Windows sync, and one-command Linux installation.",
        $false,
        $true
    ).GetAwaiter().GetResult()
} finally {
    $github.Dispose()
    $token = $null
}

$publicRelease = Get-PublicRelease
if ($publicRelease.draft -or -not $publicRelease.prerelease) {
    throw "Public release state is invalid"
}
if (@($publicRelease.assets).Count -ne $AssetNames.Count) {
    throw "Public release must contain exactly eight assets"
}
foreach ($name in $AssetNames) {
    $path = Join-Path $ArtifactDirectory $name
    $localSize = (Get-Item -LiteralPath $path).Length
    $localHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash.ToLowerInvariant()
    $asset = @($publicRelease.assets | Where-Object name -eq $name)
    if ($asset.Count -ne 1 -or $asset[0].size -ne $localSize) {
        throw "Public asset size or count mismatch for $name"
    }
    $digestProperty = $asset[0].PSObject.Properties["digest"]
    if ($digestProperty -and $digestProperty.Value -and
        $digestProperty.Value -ne "sha256:$localHash") {
        throw "Public asset digest mismatch for $name"
    }
}

New-Item -ItemType Directory -Path $VerificationDirectory -Force | Out-Null
foreach ($name in @(
    "amber-telemetry-install.sh",
    "amber-telemetry-install-windows-sync.ps1",
    "amber-telemetry-linux-amd64.sha256",
    "amber-telemetry-linux-arm64.sha256",
    "amber-telemetry-windows-amd64.exe.sha256"
)) {
    $downloaded = Join-Path $VerificationDirectory $name
    Download-PublicAsset $name $downloaded
    $localHash = (Get-FileHash -Algorithm SHA256 `
        -LiteralPath (Join-Path $ArtifactDirectory $name)).Hash
    $downloadedHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $downloaded).Hash
    if ($localHash -ne $downloadedHash) {
        throw "Anonymous download mismatch for $name"
    }
}

$linuxAsset = $publicRelease.assets | Where-Object name -eq "amber-telemetry-linux-amd64"
$head = Invoke-WebRequest -UseBasicParsing -Method Head -TimeoutSec 30 -ErrorAction Stop `
    -Uri "https://github.com/$Repository/releases/download/$ReleaseTag/amber-telemetry-linux-amd64"
$contentLength = [long]($head.Headers."Content-Length" | Select-Object -First 1)
if ($contentLength -ne [long]$linuxAsset.size) {
    throw "Linux amd64 public content length mismatch"
}

$commit = (& git -C $RepoRoot rev-parse HEAD).Trim()
Write-Output "Telemetry release published and publicly verified."
Write-Output "Repository: $Repository"
Write-Output "Tag: $ReleaseTag"
Write-Output "Commit: $commit"
Write-Output "Release: https://github.com/$Repository/releases/tag/$ReleaseTag"
