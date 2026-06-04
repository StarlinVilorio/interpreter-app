"""
Interpreter App — launcher / installer.

Compiled to "Interpreter App.exe" with PyInstaller. On double-click it:
  1. Ensures a system Python is available (offers winget install if missing).
  2. Creates the virtual environment + installs PyTorch CUDA and requirements
     (only the first time).
  3. Launches main.py and opens the browser.

The .exe must live in the app folder (next to main.py / requirements.txt).
Heavy dependencies are NOT bundled in the exe — they are installed into a
local venv on first run, which is the only reliable way to ship a CUDA app.
"""

import os
import shutil
import subprocess
import sys
import time


# ── Locate the app folder (works both frozen and as a script) ───────────────
if getattr(sys, "frozen", False):
    BASE = os.path.dirname(sys.executable)
else:
    BASE = os.path.dirname(os.path.abspath(__file__))

VENV        = os.path.join(BASE, "venv")
VENV_PY     = os.path.join(VENV, "Scripts", "python.exe")
VENV_PIP    = os.path.join(VENV, "Scripts", "pip.exe")
REQUIREMENTS = os.path.join(BASE, "requirements.txt")
MAIN        = os.path.join(BASE, "main.py")

TORCH_INDEX = "https://download.pytorch.org/whl/cu128"
NVIDIA_URL  = "https://www.nvidia.com/Download/index.aspx"

LINE = "=" * 60


def banner(msg: str) -> None:
    print(f"\n{LINE}\n   {msg}\n{LINE}\n", flush=True)


def fail(msg: str) -> None:
    print(f"\n[ERROR] {msg}\n", flush=True)
    input("Presiona ENTER para cerrar...")
    sys.exit(1)


def run(cmd, **kw) -> int:
    """Run a command, streaming its output to this console."""
    print(f"> {' '.join(cmd)}\n", flush=True)
    return subprocess.run(cmd, cwd=BASE, **kw).returncode


# ── Step 0: check the NVIDIA GPU driver ──────────────────────────────────────

def check_gpu() -> None:
    """Warn clearly if the NVIDIA driver is missing (nvidia-smi absent).
    Without it the app runs on CPU, which is far too slow for real time."""
    smi = shutil.which("nvidia-smi")
    ok = False
    if smi:
        try:
            r = subprocess.run([smi], capture_output=True, timeout=15)
            ok = (r.returncode == 0)
        except Exception:
            ok = False

    if ok:
        print("[OK] GPU NVIDIA detectada (driver instalado).", flush=True)
        return

    banner("ADVERTENCIA: no se detecto una GPU NVIDIA")
    print("No se encontro el driver de NVIDIA (nvidia-smi).", flush=True)
    print("La app FUNCIONARA, pero en modo CPU sera demasiado lenta", flush=True)
    print("para interpretacion en tiempo real.\n", flush=True)
    print("Solucion: instala el driver de tu GPU NVIDIA desde:", flush=True)
    print(f"   {NVIDIA_URL}\n", flush=True)
    try:
        import webbrowser
        webbrowser.open(NVIDIA_URL)
    except Exception:
        pass
    resp = input("Escribe  S  para continuar igual (CPU, lento), "
                 "o ENTER para salir e instalar el driver: ")
    if resp.strip().lower() != "s":
        sys.exit(0)


# ── Step 1: ensure a system Python (needed to build the venv) ────────────────

def find_system_python() -> list | None:
    for candidate in (["py", "-3"], ["python"]):
        exe = shutil.which(candidate[0])
        if exe:
            try:
                subprocess.run(candidate + ["--version"], check=True,
                               capture_output=True)
                return candidate
            except Exception:
                continue
    return None


def ensure_python() -> list:
    py = find_system_python()
    if py:
        return py

    banner("Python no encontrado — intentando instalar con winget")
    if shutil.which("winget"):
        run(["winget", "install", "-e", "--id", "Python.Python.3.12",
             "--accept-source-agreements", "--accept-package-agreements"])
        # PATH may not refresh in this process; re-check common locations
        time.sleep(2)
        py = find_system_python()
        if py:
            return py

    # Last resort: point the user to the official download
    try:
        import webbrowser
        webbrowser.open("https://www.python.org/downloads/")
    except Exception:
        pass
    fail("No se pudo instalar Python automaticamente.\n"
         "         Instala Python 3.10+ desde https://python.org\n"
         "         (marca 'Add Python to PATH') y vuelve a ejecutar.")


# ── Step 2: ensure the virtual environment + dependencies ────────────────────

def ensure_venv(system_py: list) -> None:
    if os.path.exists(VENV_PY):
        return                                  # already installed

    banner("Primera ejecucion — instalando (esto tarda varios minutos)")

    print("[1/3] Creando entorno virtual...", flush=True)
    if run(system_py + ["-m", "venv", VENV]) != 0:
        fail("No se pudo crear el entorno virtual.")

    print("\n[2/3] Instalando PyTorch con CUDA 12.8 (~2.5 GB)...", flush=True)
    if run([VENV_PY, "-m", "pip", "install", "torch", "torchvision",
            "torchaudio", "--index-url", TORCH_INDEX]) != 0:
        fail("Fallo al instalar PyTorch. Verifica tu conexion a internet.")

    print("\n[3/3] Instalando dependencias de la app...", flush=True)
    if run([VENV_PY, "-m", "pip", "install", "-r", REQUIREMENTS]) != 0:
        fail("Fallo al instalar requirements.txt")

    banner("Instalacion completa")


# ── Step 3: launch the app ───────────────────────────────────────────────────

def launch() -> None:
    if not os.path.exists(MAIN):
        fail(f"No se encontro main.py en:\n         {BASE}\n"
             "         Coloca este .exe en la carpeta de la app.")
    banner("Iniciando Interpreter App")
    print("La primera vez se descargaran los modelos (Whisper ~3 GB, MT ~1 GB).")
    print("Cuando veas 'Opening: http://localhost:7860' la app estara lista.\n")
    try:
        subprocess.run([VENV_PY, "main.py"], cwd=BASE)
    except KeyboardInterrupt:
        pass


def main() -> None:
    banner("Interpreter App")
    if not os.path.exists(VENV_PY):
        check_gpu()                 # warn before the long download if no GPU driver
        sys_py = ensure_python()
        ensure_venv(sys_py)
    launch()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        fail(f"Error inesperado: {e}")
