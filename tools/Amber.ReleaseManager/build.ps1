param(
    [switch]$Run,
    [switch]$SelfContained
)

$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
if ($PSVersionTable.PSVersion.Major -lt 6) { chcp 65001 | Out-Null }
$ErrorActionPreference = "Stop"

$project = Join-Path $PSScriptRoot "Amber.ReleaseManager.csproj"
$output = Join-Path $PSScriptRoot "publish"
$selfContainedValue = if ($SelfContained) { "true" } else { "false" }

dotnet publish $project -c Release -r win-x64 --self-contained $selfContainedValue -o $output
if ($LASTEXITCODE -ne 0) { throw "发布管理器构建失败，退出码 $LASTEXITCODE" }

$executable = Join-Path $output "Amber.ReleaseManager.exe"
if (-not (Test-Path -LiteralPath $executable)) { throw "未生成发布管理器: $executable" }
Write-Host "发布管理器: $executable" -ForegroundColor Green

if ($Run) {
    Start-Process -FilePath $executable -WorkingDirectory $output
}
