@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
REM 用法: build.bat          增量/fast 构建（默认）
REM       build.bat -Clean    全量发布构建（含类型检查、Nuitka 全量打包）
REM       build.bat -SkipFrontend -SkipPyd   仅 Nuitka 打包
REM       build.bat -Installer                增量构建并生成 Windows 安装器
REM       正式签名需设置 AMBER_SIGN_CERT_SHA1，并使用 -RequireSigning
where pwsh.exe >nul 2>&1
if not errorlevel 1 (
  pwsh.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
) else (
  powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
)
if errorlevel 1 exit /b 1
