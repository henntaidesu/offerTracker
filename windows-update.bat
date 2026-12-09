@echo off
setlocal
rem Offer Tracker - update from git (Windows)
rem Pulls the latest code (fast-forward only) and installs the dependencies that changed.
rem The app can also be updated from Settings / System / Update.
echo ========================================
echo   Offer Tracker - update
echo ========================================
echo.

set "ROOT=%~dp0"
set "API_PORT=10011"
set "GIT_TERMINAL_PROMPT=0"
cd /d "%ROOT%"

where git >nul 2>&1
if errorlevel 1 (
    echo [ERROR] git not found. Install Git: https://git-scm.com/download/win
    goto :fail
)
if not exist ".git" (
    echo [ERROR] This folder is not a git checkout.
    echo         Get the app with: git clone https://github.com/henntaidesu/offerTracker
    goto :fail
)

rem ---- a pull could overwrite local edits, so they have to be committed or stashed first ----
set "DIRTY="
for /f "delims=" %%L in ('git status --porcelain --untracked-files^=no') do set "DIRTY=1"
if defined DIRTY (
    echo [ERROR] These files have local changes:
    git status --short --untracked-files=no
    echo.
    echo Commit them, or put them aside with: git stash  ^(bring them back later with: git stash pop^)
    goto :fail
)

for /f "delims=" %%H in ('git rev-parse HEAD') do set "OLD=%%H"
for /f "delims=" %%B in ('git rev-parse --abbrev-ref HEAD') do set "BRANCH=%%B"
echo [1/3] Pulling from git ^(%BRANCH%^) ...
git pull --ff-only
if errorlevel 1 (
    echo [ERROR] git pull failed ^(no network, or local commits that are not on the server^).
    goto :fail
)
for /f "delims=" %%H in ('git rev-parse HEAD') do set "NEW=%%H"

if "%OLD%"=="%NEW%" (
    echo.
    echo Already up to date.
    git log -1 --format="  %%h %%s"
    goto :done
)

echo.
echo New commits:
git log --format="  %%h %%s" %OLD%..%NEW%
echo.

rem ---- backend dependencies (git diff --quiet exits 1 when the file changed) ----
echo [2/3] Backend dependencies ...
git diff --quiet %OLD% %NEW% -- backend/requirements.txt
if errorlevel 1 (
    where python >nul 2>&1
    if errorlevel 1 (
        echo     python not found, skipped
    ) else (
        python -m pip install -r "backend\requirements.txt"
        if errorlevel 1 (
            echo [ERROR] pip install failed.
            goto :fail
        )
    )
) else (
    echo     unchanged
)

rem ---- frontend dependencies (only when they were installed before; windows-start.bat installs them otherwise) ----
echo [3/3] Frontend dependencies ...
git diff --quiet %OLD% %NEW% -- frontend/package.json frontend/package-lock.json
if errorlevel 1 (
    if exist "frontend\node_modules" (
        pushd frontend
        call npm install
        if errorlevel 1 (
            popd
            echo [ERROR] npm install failed.
            goto :fail
        )
        popd
    ) else (
        echo     not installed yet, windows-start.bat installs them
    )
) else (
    echo     unchanged
)

echo.
echo ========================================
echo   Updated.
git log -1 --format="  %%h %%s"
set "RUNNING="
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%API_PORT% " ^| findstr LISTENING') do set "RUNNING=1"
if defined RUNNING (
    echo   The app is running: close it and run windows-start.bat again.
) else (
    echo   Start the app with windows-start.bat
)
echo ========================================

:done
echo.
pause
endlocal
exit /b 0

:fail
echo.
pause
endlocal
exit /b 1
