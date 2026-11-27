@echo off
rem Starts the SNOW:MATE server. Double-click to run. Closing this window stops it.
rem Needs: .env in this folder (gateway key) and pip install -r requirements.txt
cd /d "%~dp0"
set PYTHONUTF8=1
rem Development mode off: it polled the server every 2 seconds per tab and reloaded pages when extension files changed.
set SNOWMATE_DEV=0
echo SNOW:MATE server starting at http://127.0.0.1:8790
echo Close this window to stop it.
python -m uvicorn server.main:app --host 127.0.0.1 --port 8790
echo.
echo The server stopped. Check the error above.
pause
