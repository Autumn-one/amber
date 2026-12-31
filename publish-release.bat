@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
where pwsh.exe >nul 2>&1
if errorlevel 1 (
  echo [release] 需要 PowerShell 7 ^(pwsh.exe^)
  exit /b 1
)
pwsh.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\publish_release.ps1" -Publish %*
exit /b %ERRORLEVEL%
