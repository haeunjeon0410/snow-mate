@echo off
rem Starts the SNOW:MATE server and a Cloudflare tunnel together. Double-click to run. Closing this window stops both.
rem Shows the server address and instructor code to give to a teammate.
cd /d "%~dp0"
set PYTHONUTF8=1
python -X utf8 -m tools.demo_launcher
echo.
pause
