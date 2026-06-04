@echo off
REM Recompila "Interpreter App.exe" desde launcher.py
REM Requiere haber ejecutado setup.bat al menos una vez (necesita el venv).

if not exist venv\Scripts\pyinstaller.exe (
    echo Instalando PyInstaller en el venv...
    venv\Scripts\pip.exe install pyinstaller
)

echo Compilando Interpreter App.exe ...
venv\Scripts\pyinstaller.exe --onefile --console ^
    --name "Interpreter App" ^
    --distpath dist --workpath build_tmp --specpath build_tmp ^
    launcher.py

REM Limpieza de artefactos temporales
if exist build_tmp rmdir /s /q build_tmp

echo.
echo ====================================================
echo   Listo:  dist\Interpreter App.exe
echo ====================================================
echo.
echo Para distribuir, copia a una carpeta:
echo   - Interpreter App.exe
echo   - main.py  ui.py  state.py  transcriber.py  translator.py
echo   - requirements.txt
echo   (NO incluyas la carpeta venv)
echo.
pause
