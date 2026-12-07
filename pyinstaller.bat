@echo off
echo ========================================
echo   Offer Manager - one-click build (PyInstaller)
echo ========================================

rem ===== Version (edit this on each release) =====
set VERSION=v1.0.0

rem ===== Optional conda env. Leave it empty to use the current python =====
set CONDA_ENV=

set "ROOT=%~dp0"
set "RELEASE=%ROOT%Releases\%VERSION%"
set "EXE_NAME=OfferManager.exe"

rem ===== Activate conda env if one is configured =====
if not "%CONDA_ENV%"=="" (
    echo.
    echo Activating conda env %CONDA_ENV% ...
    call conda activate %CONDA_ENV%
    if errorlevel 1 (
        echo ERROR: failed to activate conda env %CONDA_ENV%
        pause
        exit /b 1
    )
)

rem ===== Check build dependencies =====
rem Use "python -m PyInstaller", NOT the bare "pyinstaller" command: this script is
rem named pyinstaller.bat, and cmd resolves "pyinstaller" to this file first.
echo.
echo [1/4] Checking build dependencies ...
where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: python not found. Install Python: https://www.python.org/downloads/
    pause
    exit /b 1
)
python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo pyinstaller not found, installing...
    python -m pip install pyinstaller
    if errorlevel 1 ( echo ERROR: pip install pyinstaller failed & pause & exit /b 1 )
)
rem Missing backend deps would produce an exe that fails on import at startup
python -c "import fastapi, uvicorn, playwright, faster_whisper" >nul 2>&1
if errorlevel 1 (
    echo Backend deps missing, installing from backend\requirements.txt ...
    python -m pip install -r "%ROOT%backend\requirements.txt"
    if errorlevel 1 ( echo ERROR: pip install failed & pause & exit /b 1 )
)

rem ===== Prepare release dir =====
rem Do NOT wipe the whole release dir: the data folder next to the exe holds the
rem database and browser profiles. Only the old exe is replaced.
echo.
echo [2/4] Preparing release dir %RELEASE% ...
if not exist "%RELEASE%" mkdir "%RELEASE%"
if exist "%RELEASE%\%EXE_NAME%" del /f /q "%RELEASE%\%EXE_NAME%"
if exist "%RELEASE%\%EXE_NAME%" (
    echo ERROR: cannot delete old %EXE_NAME%, is it still running? Close it first.
    pause
    exit /b 1
)
if exist "%ROOT%build" rmdir /s /q "%ROOT%build"

rem ===== Build frontend =====
echo.
echo [3/4] Building frontend ...
where npm >nul 2>&1
if errorlevel 1 (
    echo ERROR: npm not found, please install Node.js: https://nodejs.org/
    pause
    exit /b 1
)
pushd "%ROOT%frontend"
if not exist "node_modules" (
    echo Installing frontend deps...
    call npm install
    if errorlevel 1 ( echo ERROR: npm install failed & popd & pause & exit /b 1 )
)
call npm run build
if errorlevel 1 ( echo ERROR: frontend build failed & popd & pause & exit /b 1 )
popd
if not exist "%ROOT%frontend\dist\index.html" (
    echo ERROR: frontend\dist\index.html not found, frontend build may have failed
    pause
    exit /b 1
)

rem ===== Build exe =====
rem faster_whisper: its VAD model (assets\*.onnx) is data, not code. ctranslate2: its DLLs.
rem The speech model itself is not bundled: it is downloaded on first use into data\whisper.
rem Console window stays open: it shows the server log and closing it stops the server.
rem frontend\dist is bundled and read from _MEIPASS at runtime (backend/app/main.py).
rem --runtime-tmpdir: extract into "runtime" next to the exe, NOT %TEMP%. Storage Sense /
rem Disk Cleanup delete %TEMP% files after ~7 days and gut a long-running exe (see
rem backend/meipass_lock.py). The %% are doubled so cmd passes the variable through
rem literally; the bootloader expands it (it holds the exe path) at startup.
echo.
echo [4/4] Building %EXE_NAME% (single file; frontend bundled in) ...
python -m PyInstaller --onefile --console --clean --noconfirm ^
    --name OfferManager ^
    --runtime-tmpdir "%%_PYI_ARCHIVE_FILE%%\..\runtime" ^
    --icon "%ROOT%frontend\public\favicon.ico" ^
    --add-data "%ROOT%frontend\dist;frontend/dist" ^
    --hidden-import uvicorn.lifespan.on ^
    --hidden-import uvicorn.loops.auto ^
    --hidden-import uvicorn.protocols.http.auto ^
    --hidden-import uvicorn.protocols.http.h11_impl ^
    --hidden-import uvicorn.protocols.websockets.auto ^
    --hidden-import app.sync.offerbox ^
    --hidden-import app.sync.techoffer ^
    --hidden-import app.sync.send_message ^
    --collect-data faster_whisper ^
    --collect-all ctranslate2 ^
    --distpath "%RELEASE%" ^
    --workpath "%ROOT%build" ^
    --specpath "%ROOT%build" ^
    "%ROOT%backend\launcher.py"
if errorlevel 1 (
    echo ERROR: %EXE_NAME% build failed
    pause
    exit /b 1
)
if not exist "%RELEASE%\%EXE_NAME%" (
    echo ERROR: %EXE_NAME% not found in %RELEASE%
    pause
    exit /b 1
)

rem ===== Clean build intermediates =====
if exist "%ROOT%build" rmdir /s /q "%ROOT%build"

echo.
echo ========================================
echo   Build complete! Output: %RELEASE%\%EXE_NAME%
echo ========================================
echo   Double-click %EXE_NAME%, then open http://localhost:10010
echo.
echo   Data (offers.db, sync profiles, logs) is created in the "data" folder
echo   next to the exe. Back it up by copying that folder.
echo   Note: the scraper sync needs Google Chrome installed on this machine.
echo ========================================
pause
