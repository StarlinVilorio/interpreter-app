@echo off
REM Compila el instalador de la edicion Legion Go.
REM Requisitos previos:
REM   1) dist_legiongo\Interpreter App Legion Go.exe  (PyInstaller)
REM   2) whispercpp\  con los binarios Vulkan (.exe / .dll)
REM   3) Inno Setup instalado

if not exist "dist_legiongo\Interpreter App Legion Go.exe" (
    echo [ERROR] Falta el launcher compilado.
    echo         Compila primero con PyInstaller.
    pause
    exit /b 1
)
if not exist "whispercpp\whisper-server.exe" (
    echo [ERROR] Falta whispercpp\whisper-server.exe (binarios Vulkan).
    pause
    exit /b 1
)

set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo [ERROR] No se encontro ISCC.exe (Inno Setup).
    echo         winget install JRSoftware.InnoSetup
    pause
    exit /b 1
)

echo Compilando instalador Legion Go...
"%ISCC%" interpreter_app_legiongo.iss
if errorlevel 1 ( echo [ERROR] Fallo la compilacion. & pause & exit /b 1 )

echo.
echo ====================================================
echo   Listo:  ..\installer\Interpreter App Legion Go Setup.exe
echo ====================================================
pause
