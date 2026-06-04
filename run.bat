@echo off
REM Lanzador rapido. Requiere haber ejecutado setup.bat al menos una vez.

if not exist venv\Scripts\activate.bat (
    echo [ERROR] Entorno virtual no encontrado. Ejecuta setup.bat primero.
    pause
    exit /b 1
)

call venv\Scripts\activate.bat
python main.py
pause
