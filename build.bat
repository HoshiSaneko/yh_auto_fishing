@echo off
setlocal

cd /d "%~dp0"

if /I "%~1"=="help" goto :usage
if /I "%~1"=="--help" goto :usage
if /I "%~1"=="-h" goto :usage
if /I "%~1"=="/?" goto :usage

set "ICON_PATH=assets\icons\yh_auto_fishing.ico"
if not exist "%ICON_PATH%" (
    echo Icon file not found: %ICON_PATH%
    exit /b 1
)

python -m pip show pyinstaller >nul 2>nul
if errorlevel 1 (
    echo Installing PyInstaller...
    python -m pip install pyinstaller
    if errorlevel 1 exit /b 1
)

set "BUILD_MODE=--onedir"
set "ADMIN_FLAG=--uac-admin"

for %%A in (%*) do (
    if /I "%%~A"=="onefile" set "BUILD_MODE=--onefile"
    if /I "%%~A"=="--onefile" set "BUILD_MODE=--onefile"
    if /I "%%~A"=="noadmin" set "ADMIN_FLAG="
    if /I "%%~A"=="--noadmin" set "ADMIN_FLAG="
)

python -m PyInstaller ^
    %BUILD_MODE% ^
    %ADMIN_FLAG% ^
    --noconfirm ^
    --clean ^
    --name yh_auto_fishing ^
    --icon "%ICON_PATH%" ^
    --console ^
    --add-data "assets;assets" ^
    --add-data "config.json;." ^
    auto.py

if errorlevel 1 exit /b 1

echo.
echo Build finished.
if /I "%BUILD_MODE%"=="--onefile" (
    echo Executable: dist\yh_auto_fishing.exe
) else (
    echo Executable: dist\yh_auto_fishing\yh_auto_fishing.exe
)

endlocal
exit /b 0

:usage
echo Usage:
echo   build_exe.bat
echo   build_exe.bat onefile
echo   build_exe.bat noadmin
echo   build_exe.bat onefile noadmin
echo.
echo Default output:
echo   dist\yh_auto_fishing\yh_auto_fishing.exe
echo.
echo Options:
echo   onefile   Build a single exe file.
echo   noadmin   Do not request administrator permission.
endlocal
