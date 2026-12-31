@echo off
chcp 65001 >nul
where pwsh.exe >nul 2>nul
if %ERRORLEVEL% EQU 0 (
  pwsh.exe -NoLogo -NoProfile -File "%~dp0tools\Amber.ReleaseManager\build.ps1" -Run
) else (
  powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Amber.ReleaseManager\build.ps1" -Run
)
exit /b %ERRORLEVEL%
