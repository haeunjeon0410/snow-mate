@echo off
rem SNOW:MATE extension update. Double-click this file.
rem It downloads the latest extension from GitHub and replaces the extension folder next to it.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0.updater\update.ps1"
echo.
pause
