@echo off
setlocal
echo ========================================
echo   Offer Tracker - dev startup
echo ========================================
echo.

set "ROOT=%~dp0"
set "BACKEND=%ROOT%backend"
set "FRONTEND=%ROOT%frontend"
set "WEB_PORT=10010"
set "API_PORT=10011"

rem ---- python / node check (before starting anything, so a failure leaves nothing running) ----
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] python not found. Install Python: https://www.python.org/downloads/
    pause
    exit /b 1
)
for /f "delims=" %%P in ('where python') do echo Using python: %%P& goto :py_shown
:py_shown
python -c "import fastapi, uvicorn, playwright" >nul 2>&1
if errorlevel 1 (
    echo [*] Installing backend deps ...
    python -m pip install -r "%BACKEND%\requirements.txt"
    if errorlevel 1 (
        echo [ERROR] pip install failed.
        pause
        exit /b 1
    )
)
where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm not found. Install Node.js: https://nodejs.org/
    pause
    exit /b 1
)

rem ---- stale backend ----
rem A backend left over from a killed window still holds the port, and the new one would fail to bind.
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%API_PORT% " ^| findstr LISTENING') do (
    echo [*] Port %API_PORT% is held by PID %%a, stopping it ...
    taskkill /T /F /PID %%a >nul 2>&1
)

rem ---- backend ----
echo [1/2] Starting backend ^(uvicorn :%API_PORT%^) ...
pushd "%BACKEND%"
rem serve.py runs uvicorn and starts it again after the update button (settings page) has pulled an update
start "OfferTracker-Backend" /b python serve.py --host 127.0.0.1 --port %API_PORT%
popd

timeout /t 2 /nobreak >nul

rem ---- frontend ----
echo [2/2] Preparing frontend dev server ...
pushd "%FRONTEND%"
if not exist "node_modules" (
    echo Installing frontend deps ...
    call npm install
    if errorlevel 1 (
        echo [ERROR] npm install failed. Check the network or package.json
        popd
        goto :stop_backend
    )
)

echo.
echo ========================================
echo   Frontend:  http://localhost:%WEB_PORT%
echo   Backend :  http://localhost:%API_PORT%  ^(API docs: /docs^)
echo   Close this window or press Ctrl+C to stop both.
echo ========================================
echo.

call npm run dev
popd

:stop_backend
echo.
echo Stopping backend on port %API_PORT% ...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%API_PORT% " ^| findstr LISTENING') do taskkill /T /F /PID %%a >nul 2>&1
endlocal
