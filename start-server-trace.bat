@echo off
rem Same as start-server.bat, but records each question's steps to the local Phoenix (run tools\phoenix.bat first).
cd /d "%~dp0"
set PYTHONUTF8=1
set SNOWMATE_TRACE=1
echo SNOW:MATE server (tracing to http://127.0.0.1:6006) starting at http://127.0.0.1:8790
python -m uvicorn server.main:app --host 127.0.0.1 --port 8790
echo.
echo The server stopped. Check the error above.
pause
