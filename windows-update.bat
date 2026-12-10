@echo off
setlocal
rem Offer Tracker - update from git (Windows)
rem Looks for a new version, shows what changed and asks before installing it (fast-forward pull + the dependencies
rem that changed). After the update the app is (re)started with windows-start.bat.
rem The app can also be updated from Settings / System / Update.
echo ========================================
echo   Offer Tracker - update
echo ========================================
echo.

set "ROOT=%~dp0"
set "WEB_PORT=10010"
set "API_PORT=10011"
set "GIT_TERMINAL_PROMPT=0"
set "PY=%ROOT%.venv\Scripts\python.exe"
rem a Node.js that windows-start.bat downloaded goes first on PATH
if exist "%ROOT%.tools\node\node.exe" set "PATH=%ROOT%.tools\node;%PATH%"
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
git rev-parse --abbrev-ref @{u} >nul 2>&1
if errorlevel 1 (
    echo [ERROR] The current branch has no remote branch to update from.
    goto :fail
)

echo [1/4] Checking for updates ...
git fetch --quiet
if errorlevel 1 (
    echo [ERROR] git fetch failed ^(no network?^).
    goto :fail
)
for /f "delims=" %%N in ('git rev-list --count HEAD..@{u}') do set "BEHIND=%%N"
for /f "delims=" %%N in ('git rev-list --count @{u}..HEAD') do set "AHEAD=%%N"
if "%BEHIND%"=="0" (
    echo.
    echo Already up to date.
    git log -1 --format="  %%h %%s"
    goto :done
)

echo.
echo %BEHIND% new update(s):
git log --format="  %%h %%s" HEAD..@{u}
echo.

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
if not "%AHEAD%"=="0" (
    echo [ERROR] There are %AHEAD% local commit^(s^) that are not on the server, so the update cannot fast-forward.
    goto :fail
)

rem ---- nothing is installed without the user's OK ----
set "ANSWER=Y"
set /p "ANSWER=Update now? The running app will be restarted. [Y/n] "
if /i "%ANSWER:~0,1%"=="n" (
    echo Update cancelled.
    goto :done
)

for /f "delims=" %%H in ('git rev-parse HEAD') do set "OLD=%%H"
echo [2/4] Pulling from git ...
git merge --ff-only --quiet @{u}
if errorlevel 1 (
    echo [ERROR] git pull failed.
    goto :fail
)
for /f "delims=" %%H in ('git rev-parse HEAD') do set "NEW=%%H"

rem ---- dependencies (git diff --quiet exits 1 when the files changed) ----
echo [3/4] Dependencies ...
git diff --quiet %OLD% %NEW% -- backend/requirements.txt
if errorlevel 1 if exist "%PY%" (
    "%PY%" -m pip install -r "backend\requirements.txt"
    if errorlevel 1 (
        echo [ERROR] pip install failed. Run it again with: .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
        goto :fail
    )
)
git diff --quiet %OLD% %NEW% -- frontend/package.json frontend/package-lock.json
if errorlevel 1 if exist "frontend\node_modules" (
    pushd frontend
    call npm install
    if errorlevel 1 (
        popd
        echo [ERROR] npm install failed. Run it again with: cd frontend ^&^& npm install
        goto :fail
    )
    popd
)

echo.
echo Updated to:
git log -1 --format="  %%h %%s"
echo.

rem ---- restart: stop the running app (its windows-start.bat window ends with it), then start it again here ----
echo [4/4] Restarting the app ...
for %%P in (%WEB_PORT% %API_PORT%) do (
    for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%%P " ^| findstr LISTENING') do (
        echo     stopping the app on port %%P ^(PID %%a^) ...
        taskkill /T /F /PID %%a >nul 2>&1
    )
)
rem the old start script stops the backend port once its frontend is gone: let it finish before the new one starts
timeout /t 3 /nobreak >nul
endlocal & call "%ROOT%windows-start.bat"
exit /b 0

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
