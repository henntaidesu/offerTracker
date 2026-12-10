@echo off
setlocal
set "FAILED="
echo ========================================
echo   Offer Tracker - dev startup
echo ========================================
echo.

set "ROOT=%~dp0"
set "BACKEND=%ROOT%backend"
set "FRONTEND=%ROOT%frontend"
set "WEB_PORT=10010"
set "API_PORT=10011"
set "VENV=%ROOT%.venv"
set "PY=%VENV%\Scripts\python.exe"
rem Python / Node.js are downloaded into .tools when the PC has none (see :get_python / :get_node at the end)
set "TOOLS=%ROOT%.tools"
set "PBS_TAG=20261208"
set "PY_VER=3.12.16"
set "NODE_VER=26.15.0"
set "PY_ARCH=x86_64"
set "NODE_ARCH=x64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" (
    set "PY_ARCH=aarch64"
    set "NODE_ARCH=arm64"
)
set "CURL=%SystemRoot%\System32\curl.exe"
set "TAR=%SystemRoot%\System32\tar.exe"
rem The backend needs Python >= 3.10 (it uses `X | None` annotations). A conda python is skipped: a venv made
rem from it cannot load conda's DLLs unless the env is activated.
set "PY_CHECK=import os, sys; sys.exit(sys.version_info < (3, 10) or os.path.isdir(os.path.join(sys.base_prefix, 'conda-meta')))"

rem Make sure we never pick up an active conda env by accident.
if defined CONDA_PREFIX echo [*] Ignoring active conda env ^(%CONDA_PREFIX%^), using .venv instead.

rem ---- python / venv check (before starting anything, so a failure leaves nothing running) ----
if not exist "%PY%" goto :create_venv
"%PY%" -c "%PY_CHECK%" >nul 2>&1
if not errorlevel 1 goto :venv_ready
echo [*] %VENV% uses an old or conda Python, recreating it ...
rmdir /s /q "%VENV%"

:create_venv
rem Prefer the py launcher (it finds every installed version), then python on PATH, then one downloaded earlier.
set "SYS_PY="
for %%V in (3.13 3.12 3.11 3.10 3.14) do if not defined SYS_PY (
    py -%%V -c "%PY_CHECK%" >nul 2>&1 && set "SYS_PY=py -%%V"
)
if not defined SYS_PY (
    python -c "%PY_CHECK%" >nul 2>&1 && set "SYS_PY=python"
)
if not defined SYS_PY if exist "%TOOLS%\python\python.exe" set SYS_PY="%TOOLS%\python\python.exe"
if not defined SYS_PY call :get_python
if not defined SYS_PY (
    pause
    exit /b 1
)
echo [*] Creating virtualenv at %VENV% using %SYS_PY% ...
%SYS_PY% -m venv "%VENV%"
if errorlevel 1 (
    echo [ERROR] Failed to create the virtualenv.
    pause
    exit /b 1
)
"%PY%" -m pip install --upgrade pip

:venv_ready
echo Using python: %PY%
"%PY%" --version
"%PY%" -c "import fastapi, uvicorn, playwright" >nul 2>&1
if errorlevel 1 (
    echo [*] Installing backend deps ...
    "%PY%" -m pip install -r "%BACKEND%\requirements.txt"
    if errorlevel 1 (
        echo [ERROR] pip install failed.
        pause
        exit /b 1
    )
)

rem ---- node check (a Node.js downloaded earlier goes first on PATH) ----
if exist "%TOOLS%\node\node.exe" set "PATH=%TOOLS%\node;%PATH%"
call :node_ok
if errorlevel 1 call :get_node
if errorlevel 1 (
    pause
    exit /b 1
)
for /f "delims=" %%v in ('node --version') do echo Using node: %%v

rem ---- already running? ----
rem A second start would stop the running backend and then fail on the frontend port, leaving nothing working.
call :port_pid %WEB_PORT% WEB_PID
if defined WEB_PID (
    echo [ERROR] Port %WEB_PORT% is already in use by PID %WEB_PID%: Offer Tracker is probably running already.
    echo         Open http://localhost:%WEB_PORT% in the browser, or close the other start window first.
    pause
    exit /b 1
)

rem ---- stale backend ----
rem A backend left over from a killed window still holds the port, and the new one would fail to bind.
call :port_pid %API_PORT% API_PID
if defined API_PID (
    echo [*] Port %API_PORT% is held by PID %API_PID%, stopping it ...
    taskkill /T /F /PID %API_PID% >nul 2>&1
)

rem ---- backend ----
echo [1/2] Starting backend ^(uvicorn :%API_PORT%^) ...
rem this file appears when the backend process ends, so a crash during startup is noticed below
set "BACKEND_EXITED=%TEMP%\offertracker-backend-%RANDOM%%RANDOM%.exited"
if exist "%BACKEND_EXITED%" del "%BACKEND_EXITED%"
pushd "%BACKEND%"
rem serve.py runs uvicorn and starts it again after the update button (settings page) has pulled an update
start "OfferTracker-Backend" /b cmd /c ""%PY%" serve.py --host 127.0.0.1 --port %API_PORT% & type nul > "%BACKEND_EXITED%""
popd

rem wait until it answers (the first start imports faster-whisper etc. and can take a while); stop if it crashed
set /a WAITED=0
<nul set /p "=    waiting for backend"
:wait_backend
if exist "%BACKEND_EXITED%" (
    del "%BACKEND_EXITED%" >nul 2>&1
    echo.
    echo [ERROR] Backend exited during startup, see the traceback above.
    pause
    exit /b 1
)
"%CURL%" -s --noproxy "*" --max-time 2 -o nul "http://127.0.0.1:%API_PORT%/api/settings" >nul 2>&1
if not errorlevel 1 (
    echo  ok
    goto :backend_ready
)
set /a WAITED+=1
if %WAITED% geq 120 (
    echo.
    echo [!] Backend has not answered after 120 seconds, starting the frontend anyway ...
    goto :backend_ready
)
<nul set /p "=."
timeout /t 1 /nobreak >nul
goto :wait_backend
:backend_ready

rem ---- frontend ----
echo [2/2] Preparing frontend dev server ...
pushd "%FRONTEND%"
if not exist "node_modules" (
    echo Installing frontend deps ...
    call npm install
    if errorlevel 1 (
        echo [ERROR] npm install failed. Check the network or package.json
        popd
        set "FAILED=1"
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
set "DEV_RC=%ERRORLEVEL%"
rem stopping with Ctrl+C ends it with STATUS_CONTROL_C_EXIT (or 130 from node): a normal stop, not an error
if "%DEV_RC%"=="-1073741510" set "DEV_RC=0"
if "%DEV_RC%"=="3221225786" set "DEV_RC=0"
if "%DEV_RC%"=="130" set "DEV_RC=0"
if not "%DEV_RC%"=="0" (
    echo.
    echo [ERROR] The frontend dev server stopped with an error, see the messages above.
    set "FAILED=1"
)
popd

:stop_backend
echo.
echo Stopping backend on port %API_PORT% ...
call :port_pid %API_PORT% API_PID
if defined API_PID taskkill /T /F /PID %API_PID% >nul 2>&1
rem the backend's exit leaves its marker file behind
timeout /t 1 /nobreak >nul
if exist "%BACKEND_EXITED%" del "%BACKEND_EXITED%" >nul 2>&1
rem keep the window open on an error, so it can be read (a double-clicked window closes at once otherwise)
if defined FAILED (
    pause
    endlocal
    exit /b 1
)
endlocal
exit /b 0

rem ---- PID listening on port %1, into variable %2 (empty when the port is free) ----
rem netstat is not used: on some Windows builds it leaves listeners out or shows them as PID 0, and keeps
rem showing a PID 0 "LISTENING" line after the process is gone, which looked like Offer Tracker still running.
:port_pid
set "%~2="
for /f %%a in ('powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort %~1 -ErrorAction SilentlyContinue | Where-Object { $_.RemotePort -eq 0 -and $_.OwningProcess -ne 0 } | Select-Object -ExpandProperty OwningProcess -First 1"') do set "%~2=%%a"
exit /b 0

rem ---- Vite needs Node.js ^20.19 or >=22.12 ----
:node_ok
where npm >nul 2>&1
if errorlevel 1 exit /b 1
node -e "const [a, b] = process.versions.node.split('.').map(Number); process.exit(a > 22 || (a === 22 && b >= 12) || (a === 20 && b >= 19) ? 0 : 1)" >nul 2>&1
if errorlevel 1 exit /b 1
exit /b 0

rem ---- no usable Python: download a standalone build (python-build-standalone) into .tools\python ----
:get_python
echo [*] Python 3.10+ not found. Downloading Python %PY_VER% into %TOOLS%\python ...
if not exist "%TOOLS%" mkdir "%TOOLS%"
if exist "%TOOLS%\python" rmdir /s /q "%TOOLS%\python"
"%CURL%" -L --fail --progress-bar -o "%TOOLS%\python.tar.gz" "https://github.com/astral-sh/python-build-standalone/releases/download/%PBS_TAG%/cpython-%PY_VER%+%PBS_TAG%-%PY_ARCH%-pc-windows-msvc-install_only.tar.gz"
if errorlevel 1 goto :download_failed
"%TAR%" -xzf "%TOOLS%\python.tar.gz" -C "%TOOLS%"
if errorlevel 1 goto :download_failed
del "%TOOLS%\python.tar.gz"
set SYS_PY="%TOOLS%\python\python.exe"
exit /b 0

rem ---- no usable Node.js: download the official zip into .tools\node ----
:get_node
echo [*] Node.js 20.19+ / 22.12+ not found. Downloading Node.js %NODE_VER% into %TOOLS%\node ...
if not exist "%TOOLS%" mkdir "%TOOLS%"
if exist "%TOOLS%\node" rmdir /s /q "%TOOLS%\node"
"%CURL%" -L --fail --progress-bar -o "%TOOLS%\node.zip" "https://nodejs.org/dist/v%NODE_VER%/node-v%NODE_VER%-win-%NODE_ARCH%.zip"
if errorlevel 1 goto :download_failed
"%TAR%" -xf "%TOOLS%\node.zip" -C "%TOOLS%"
if errorlevel 1 goto :download_failed
del "%TOOLS%\node.zip"
ren "%TOOLS%\node-v%NODE_VER%-win-%NODE_ARCH%" node
set "PATH=%TOOLS%\node;%PATH%"
exit /b 0

:download_failed
echo [ERROR] Download failed. Check the network and start again.
exit /b 1
