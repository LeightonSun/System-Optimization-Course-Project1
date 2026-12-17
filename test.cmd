@echo off
setlocal
set "BOLT_EXPECTED_REV="
set /p "BOLT_EXPECTED_REV="<"%~dp0llvm-revision.txt"
if not defined BOLT_EXPECTED_REV (
    echo Missing llvm-revision.txt next to the launcher.
    exit /b 1
)
set "FALLBACK="
if "%~1"=="" set "FALLBACK=run"
set "IMAGE=bolt-course/hot-leaves:eee0abf5"
set "ARCHIVE=%~dp0build\bolt-hot-leaves-linux-amd64.tar.gz"
set "REPORTS=%~dp0results"
where docker.exe >nul 2>&1
if errorlevel 1 (
    echo Install Docker Desktop for Linux containers first.
    exit /b 1
)
docker info --format "{{.OSType}}" >nul 2>&1
if errorlevel 1 (
    echo Starting Docker Desktop. Switch to Linux containers if needed.
    docker desktop start --timeout 150
    if errorlevel 1 exit /b 1
)
for /f "delims=" %%V in ('docker info --format "{{.OSType}}"') do set "DOCKER_OS=%%V"
if /i not "%DOCKER_OS%"=="linux" (
    echo This image needs a Linux Docker engine.
    exit /b 1
)
docker image inspect "%IMAGE%" >nul 2>&1
if errorlevel 1 (
    if not exist "%ARCHIVE%" (
        echo Image missing. Put the course archive at "%ARCHIVE%" and run again.
        exit /b 1
    )
    docker load -i "%ARCHIVE%"
    if errorlevel 1 exit /b 1
)
if not exist "%REPORTS%" mkdir "%REPORTS%"
echo Saving reports under "%REPORTS%"
docker run --env BOLT_EXPECTED_REV --pull=never --rm --network none --cap-drop ALL --security-opt no-new-privileges --mount "type=bind,source=%REPORTS%,target=/reports" "%IMAGE%" --export /reports %FALLBACK% %*
exit /b %errorlevel%
