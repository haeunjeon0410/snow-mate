@echo off
rem SNOW:MATE server for a teammate PC. Double-click this file.
rem First run: creates a Python environment, installs packages, and asks for the API key once (saved in .env next to this file).
rem Keep the window open while studying. Closing it stops the server.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0.updater\server.ps1"
echo.
pause
