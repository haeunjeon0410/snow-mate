@echo off
rem Phoenix (local trace viewer for SNOW:MATE). Double-click, then open http://127.0.0.1:6006
rem Runs only on this PC (127.0.0.1). Data stays in ..\phoenix\data. Phoenix usage telemetry is off.
rem Start the server with SNOWMATE_TRACE=1 (start-server-trace.bat) so each question shows up here.
rem One-time setup: python -m venv ..\phoenix  then  ..\phoenix\Scripts\python -m pip install arize-phoenix
cd /d "%~dp0.."
set PHOENIX_HOST=127.0.0.1
set PHOENIX_PORT=6006
set PHOENIX_TELEMETRY_ENABLED=false
set "PHOENIX_WORKING_DIR=%~dp0..\..\phoenix\data"
if not exist "%~dp0..\..\phoenix\Scripts\phoenix.exe" (
  echo Phoenix is not installed. See the one-time setup line at the top of this file.
  pause
  exit /b 1
)
"%~dp0..\..\phoenix\Scripts\phoenix.exe" serve
pause
