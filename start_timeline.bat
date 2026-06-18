@echo off
cd /d "%~dp0"

set "PY=python"
if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"

rem Skip if auth server already listening (avoid duplicate 5174 on re-login scripts)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /r "127.0.0.1:5174.*LISTENING"') do (
  echo Auth server already running on 5174 ^(PID %%a^).
  goto :web
)
start "Time Rings - Auth" cmd /k "%PY%" gcal_auth_server.py

:web
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173 " ^| findstr LISTENING') do (
  echo Web server already running on 5173 ^(PID %%a^).
  goto :open
)
start "Time Rings - Web" cmd /k "%PY%" -m http.server 5173

:open
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:5173/time_rings_gcal_mvp.html"
