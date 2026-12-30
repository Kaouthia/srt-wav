@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if /i "%~1"=="--update" (
    for %%F in (compose.yaml Dockerfile app.py index.html) do if not exist "%%F" (
        echo Run setup.cmd --update from an existing SRT to WAV / M4A installation.
        exit /b 1
    )
) else (
    for /f "delims=" %%F in ('dir /b /a') do if /i not "%%F"=="setup.cmd" (
        echo Start in an empty folder, or run setup.cmd --update to update an existing installation.
        exit /b 1
    )
)

powershell.exe -NoProfile -Command "$v = docker compose version --short; if ($LASTEXITCODE -ne 0 -or $v -notmatch '^v?(\d+\.\d+\.\d+)' -or [version]$Matches[1] -lt [version]'2.30.0') { exit 1 }"
if errorlevel 1 (
    echo Docker Compose v2.30.0 or newer is required. Please update Docker Desktop.
    exit /b 1
)
docker info >nul || (
    echo Start Docker Desktop with Linux containers, then try again.
    exit /b 1
)

echo Checking for the latest published release...
set "SRT_WAV_VERSION="
for /f "delims=" %%V in ('powershell.exe -NoProfile -Command "try { $r=Invoke-RestMethod 'https://api.github.com/repos/Kaouthia/srt-wav/releases/latest' -ErrorAction Stop } catch { exit 1 }; if (-not $r.draft -and -not $r.prerelease -and $r.tag_name -cmatch '^v([0-9]+\.[0-9]+\.[0-9]+)$') { $Matches[1] }"') do set "SRT_WAV_VERSION=%%V"
if not defined SRT_WAV_VERSION (
    echo Cannot find a published release tagged vX.Y.Z. Check GitHub and your connection.
    exit /b 1
)
echo Downloading SRT to WAV / M4A v%SRT_WAV_VERSION%...
set "archive=.srt-wav-%RANDOM%-%RANDOM%.tar.gz"
if exist "%archive%" exit /b 1
curl.exe -fsSL "https://github.com/Kaouthia/srt-wav/archive/refs/tags/v%SRT_WAV_VERSION%.tar.gz" -o "%archive%"
if errorlevel 1 (
    if exist "%archive%" del "%archive%"
    exit /b 1
)

rem Read the remaining commands as one block before replacing this script.
(
    tar.exe -xzf "%archive%" --strip-components=1 --exclude="*/cache" --exclude="*/output" --exclude="*/.git" --exclude="*/.env" || (
        del "%archive%"
        exit /b 1
    )
    del "%archive%"
    powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $path=Join-Path (Get-Location) '.env'; $lines=@(); if (Test-Path -LiteralPath $path) { $lines=@([IO.File]::ReadAllLines($path) -cnotmatch '^\s*(export\s+)?SRT_WAV_VERSION\s*=') }; [IO.File]::WriteAllLines($path, $lines + ('SRT_WAV_VERSION=' + $env:SRT_WAV_VERSION))" || exit /b 1
    docker compose up --build -d || exit /b 1
    echo Open http://localhost:7860 when the application has started.
    exit /b 0
)
