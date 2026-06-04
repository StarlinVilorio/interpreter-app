@echo off
REM Compila el instalador con asistente (Inno Setup).
REM Requisitos previos:
REM   1) dist\Interpreter App.exe  (ejecuta build_exe.bat primero)
REM   2) Inno Setup instalado      (winget install JRSoftware.InnoSetup)

if not exist "dist\Interpreter App.exe" (
    echo [ERROR] Falta dist\Interpreter App.exe
    echo         Ejecuta build_exe.bat primero.
    pause
    exit /b 1
)

set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo [ERROR] No se encontro ISCC.exe (Inno Setup).
    echo         Instala con:  winget install JRSoftware.InnoSetup
    pause
    exit /b 1
)

echo Compilando instalador...
"%ISCC%" interpreter_app.iss
if errorlevel 1 (
    echo [ERROR] Fallo la compilacion del instalador.
    pause
    exit /b 1
)

echo.
echo ====================================================
echo   Listo:  installer\Interpreter App Setup.exe
echo ====================================================
echo.
echo Eso es lo unico que compartes. El usuario ejecuta el
echo instalador, elige carpeta, y obtiene accesos directos
echo en el menu inicio / escritorio + desinstalador.
echo.
pause
