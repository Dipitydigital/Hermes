@echo off
REM Launch the Edge Trader Dashboard on Windows via WSL

echo ==============================================
echo   EDGE TRADER DASHBOARD
echo   Starting on http://localhost:8888
echo ==============================================
echo.
echo Open your browser to: http://localhost:8888
echo Press Ctrl+C to stop
echo.

wsl -e bash -c "cd '/home/von_druitt/projects/Black Market' && source .venv/bin/activate && python dashboard/api/server.py --port 8888"
