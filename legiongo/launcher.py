"""
Interpreter App — Legion Go launcher / installer.

Compiled to "Interpreter App Legion Go.exe". On first run it:
  1. Ensures a system Python (winget install if missing).
  2. Creates a venv and installs CPU PyTorch + the app requirements.
     (No CUDA — the Legion Go has an AMD GPU; STT uses whisper.cpp + Vulkan.)
  3. Downloads the Whisper large-v3-turbo GGUF model into whispercpp\models\.
  4. Launches main.py (which starts the Vulkan whisper-server + the UI).

The whisper.cpp Vulkan binaries are shipped by the installer (whispercpp\).
"""

import os
import shutil
import subprocess
import sys
import time
import urllib.request

if getattr(sys, "frozen", False):
    BASE = os.path.dirname(sys.executable)
else:
    BASE = os.path.dirname(os.path.abspath(__file__))

VENV         = os.path.join(BASE, "venv")
VENV_PY      = os.path.join(VENV, "Scripts", "python.exe")
REQUIREMENTS = os.path.join(BASE, "requirements.txt")
MAIN         = os.path.join(BASE, "main.py")

MODELS_DIR   = os.path.join(BASE, "whispercpp", "models")
MODEL_FILE   = os.path.join(MODELS_DIR, "ggml-large-v3-turbo.bin")
MODEL_URL    = ("https://huggingface.co/ggerganov/whisper.cpp/"
                "resolve/main/ggml-large-v3-turbo.bin")

LINE = "=" * 60


def banner(msg): print(f"\n{LINE}\n   {msg}\n{LINE}\n", flush=True)
def fail(msg):
    print(f"\n[ERROR] {msg}\n", flush=True)
    input("Presiona ENTER para cerrar...")
    sys.exit(1)
def run(cmd):
    print(f"> {' '.join(cmd)}\n", flush=True)
    return subprocess.run(cmd, cwd=BASE).returncode


# ── Python ───────────────────────────────────────────────────────────────────

def find_system_python():
    for c in (["py", "-3"], ["python"]):
        if shutil.which(c[0]):
            try:
                subprocess.run(c + ["--version"], check=True, capture_output=True)
                return c
            except Exception:
                pass
    return None


def ensure_python():
    py = find_system_python()
    if py:
        return py
    banner("Python no encontrado — intentando instalar con winget")
    if shutil.which("winget"):
        run(["winget", "install", "-e", "--id", "Python.Python.3.12",
             "--accept-source-agreements", "--accept-package-agreements"])
        time.sleep(2)
        py = find_system_python()
        if py:
            return py
    try:
        import webbrowser
        webbrowser.open("https://www.python.org/downloads/")
    except Exception:
        pass
    fail("Instala Python 3.10+ desde https://python.org y reintenta.")


# ── Venv + CPU dependencies ──────────────────────────────────────────────────

def ensure_venv(system_py):
    if os.path.exists(VENV_PY):
        return
    banner("Primera ejecucion — instalando dependencias (varios minutos)")
    print("[1/3] Creando entorno virtual...", flush=True)
    if run(system_py + ["-m", "venv", VENV]) != 0:
        fail("No se pudo crear el entorno virtual.")
    print("\n[2/3] Instalando PyTorch (CPU)...", flush=True)
    if run([VENV_PY, "-m", "pip", "install", "torch"]) != 0:
        fail("Fallo al instalar PyTorch.")
    print("\n[3/3] Instalando dependencias de la app...", flush=True)
    if run([VENV_PY, "-m", "pip", "install", "-r", REQUIREMENTS]) != 0:
        fail("Fallo al instalar requirements.txt")
    banner("Dependencias instaladas")


# ── Whisper model download ───────────────────────────────────────────────────

def ensure_model():
    if os.path.exists(MODEL_FILE):
        return
    os.makedirs(MODELS_DIR, exist_ok=True)
    banner("Descargando modelo Whisper large-v3-turbo (~1.6 GB, una sola vez)")

    tmp = MODEL_FILE + ".part"
    last = [0.0]

    def hook(blocks, bs, total):
        if total <= 0:
            return
        pct = blocks * bs / total * 100
        if pct - last[0] >= 2 or pct >= 100:
            last[0] = pct
            done = blocks * bs / 1024 / 1024
            tot  = total / 1024 / 1024
            print(f"\r   {pct:5.1f}%   {done:6.0f} / {tot:6.0f} MB", end="", flush=True)

    try:
        urllib.request.urlretrieve(MODEL_URL, tmp, hook)
        print()
        os.replace(tmp, MODEL_FILE)
    except Exception as e:
        try:
            os.remove(tmp)
        except Exception:
            pass
        fail(f"No se pudo descargar el modelo.\n         {e}\n"
             "         Verifica tu conexion a internet e intenta de nuevo.")
    banner("Modelo listo")


# ── Launch ───────────────────────────────────────────────────────────────────

def launch():
    if not os.path.exists(MAIN):
        fail(f"No se encontro main.py en:\n         {BASE}")
    banner("Iniciando Interpreter App (Legion Go)")
    print("Driver recomendado: AMD Adrenalin actualizado (soporte Vulkan).")
    print("Cuando veas 'Opening: http://localhost:7860' la app estara lista.\n")
    try:
        subprocess.run([VENV_PY, "main.py"], cwd=BASE)
    except KeyboardInterrupt:
        pass


def main():
    banner("Interpreter App — Legion Go (AMD Vulkan)")
    first_run = not os.path.exists(VENV_PY)
    if first_run:
        sys_py = ensure_python()
        ensure_venv(sys_py)
    ensure_model()
    launch()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        fail(f"Error inesperado: {e}")
