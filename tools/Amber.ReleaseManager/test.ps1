param(
    [string]$AssemblyPath = (Join-Path $PSScriptRoot "publish\Amber.ReleaseManager.dll")
)

$ErrorActionPreference = "Stop"
$resolvedAssembly = (Resolve-Path -LiteralPath $AssemblyPath).Path
Add-Type -Path $resolvedAssembly

$normalised = [Amber.ReleaseManager.RepositoryBinding]::Normalise(" Example/Amber/ ")
if ($normalised -ne "Example/Amber") {
    throw "仓库名称规范化失败: $normalised"
}
if (-not [Amber.ReleaseManager.RepositoryBinding]::Matches(
        "Example/Amber", " example/amber/ ")) {
    throw "等价仓库未被识别为同一绑定"
}
if ([Amber.ReleaseManager.RepositoryBinding]::Matches(
        "example/amber", "example/other")) {
    throw "不同仓库被错误识别为同一绑定"
}
if ([Amber.ReleaseManager.RepositoryBinding]::Matches("", "")) {
    throw "空仓库被错误识别为有效绑定"
}

Write-Host "Repository binding tests passed" -ForegroundColor Green

$replacementTests = Join-Path $PSScriptRoot "..\Amber.ReleaseManager.Tests\Amber.ReleaseManager.Tests.csproj"
& dotnet run --project $replacementTests -c Release
if ($LASTEXITCODE -ne 0) {
    throw "Release asset replacement tests failed with exit code $LASTEXITCODE"
}
