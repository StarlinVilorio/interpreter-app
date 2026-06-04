@echo off
setlocal enabledelayedexpansion

echo.
echo ====================================================
echo   Interpreter App  -  Setup para Windows
echo ====================================================
echo.

REM ── Detectar Python (py launcher o python directo) ───────────────────────
set PY=
where py >nul 2>&1 && set PY=py
if "%PY%"=="" (
    where python >nul 2>&1 && set PY=python
)
if "%PY%"=="" (
    echo [ERROR] Python no encontrado.
    echo         Instala Python 3.10+ desde https://python.org
    echo         Asegurate de marcar "Add Python to PATH" durante la instalacion.
    pause
    exit /b 1
)
for /f "tokens=2" %%v in ('"%PY%" --version 2^>^&1') do set PYVER=%%v
echo [OK] Python %PYVER% detectado via "%PY%"

echo.

REM ── Crear entorno virtual ────────────────────────────────────────────────
echo [1/4] Creando entorno virtual (venv)...
if exist venv (
    echo       venv ya existe, se reutiliza.
) else (
    %PY% -m venv venv
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
    echo       OK
)

echo.

REM ── Activar venv ────────────────────────────────────────────────────────
echo [2/4] Activando entorno virtual...
call venv\Scripts\activate.bat
if errorlevel 1 (
    echo [ERROR] No se pudo activar el entorno virtual.
    pause
    exit /b 1
)
echo       OK

echo.

REM ── PyTorch con CUDA 12.8 ────────────────────────────────────────────────
echo [3/4] Instalando PyTorch con soporte CUDA 12.8...
echo       (RTX 5080 - descarga ~2.5 GB, puede tardar varios minutos)
echo.
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128
if errorlevel 1 (
    echo [ERROR] Fallo al instalar PyTorch.
    echo         Verifica tu conexion a internet e intenta de nuevo.
    pause
    exit /b 1
)
echo.
echo       OK

echo.

REM ── Resto de dependencias ────────────────────────────────────────────────
echo [4/4] Instalando dependencias (faster-whisper, MarianMT, Gradio, etc.)...
echo.
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Fallo al instalar requirements.txt
    pause
    exit /b 1
)
echo.
echo       OK

echo.
echo ====================================================
echo   IMPORTANTE: VB-Cable (audio virtual gratuito)
echo ====================================================
echo.
echo   Para capturar el audio del sistema necesitas VB-Cable:
echo.
echo   1. Descarga GRATIS: https://vb-audio.com/Cable/
echo   2. Ejecuta el instalador como Administrador
echo   3. Reinicia Windows
echo   4. En Windows: Configuracion de sonido ^> Grabacion ^>
echo      selecciona "CABLE Output" como dispositivo predeterminado
echo   5. En la app: selecciona ese mismo dispositivo en el dropdown
echo.
echo ====================================================
echo.

REM ── Verificar CUDA ────────────────────────────────────────────────────────
echo Verificando soporte CUDA...
python -c "import torch; cuda=torch.cuda.is_available(); gpu=torch.cuda.get_device_name(0) if cuda else 'N/A'; print(f'CUDA: {cuda}  |  GPU: {gpu}')"
echo.

REM ── Lanzar app ──────────────────────────────────────────────────────────
echo Setup completado. Iniciando Interpreter App...
echo.
echo Para iniciar la app en el futuro, usa run.bat
echo.

python main.py

pause
