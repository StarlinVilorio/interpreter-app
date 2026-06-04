"""
Interpreter App — Legion Go edition (AMD Radeon 780M via Vulkan).

STT:  whisper.cpp server (whisper-server.exe) with the Vulkan backend → the
      model stays warm on the iGPU, so chunks are fast (real-time friendly).
MT:   MarianMT (EN→ES) on CPU.  ES→EN uses whisper.cpp's translate task on GPU.

Front-end (browser getDisplayMedia → POST /api/audio) is identical to the CUDA
edition. Only the transcription engine changed.
"""

import atexit
import logging
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import webbrowser

import numpy as np
import requests
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware

UI_PORT  = 7860
WS_STT   = 8090            # local whisper.cpp server port

# ── Locate app folder + whisper.cpp assets ───────────────────────────────────
BASE       = os.path.dirname(os.path.abspath(__file__))
WCPP_DIR   = os.path.join(BASE, "whispercpp")
WCPP_EXE   = os.path.join(WCPP_DIR, "whisper-server.exe")
MODELS_DIR = os.path.join(WCPP_DIR, "models")
# Prefer turbo (production); fall back to base (dev/testing).
_MODEL_CANDIDATES = ["ggml-large-v3-turbo.bin", "ggml-large-v3.bin", "ggml-base.bin"]


# ---------------------------------------------------------------------------
# HTML middleware — injects interpreter.css + interpreter.js into every page
# ---------------------------------------------------------------------------

class _InjectAssets(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        resp = await call_next(request)
        if "text/html" not in resp.headers.get("content-type", ""):
            return resp
        body = b"".join([c async for c in resp.body_iterator])
        if b"</head>" in body:
            inject = (
                b'<link rel="stylesheet" href="/interpreter.css">'
                b'<script src="/interpreter.js"></script></head>'
            )
            body = body.replace(b"</head>", inject, 1)
        hdrs = dict(resp.headers)
        hdrs["content-length"] = str(len(body))
        return Response(body, resp.status_code, hdrs, media_type="text/html")


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [%(levelname)-8s]  %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)
logging.getLogger("asyncio").setLevel(logging.CRITICAL)


# ---------------------------------------------------------------------------
# Smart audio accumulator — live partials + larger final paragraphs
# (identical behaviour to the CUDA edition)
# ---------------------------------------------------------------------------

class _SmartAccumulator:
    SR            = 16_000
    RMS_THRESH    = 0.010
    PAUSE_S       = 1.00
    MIN_S         = 1.0
    MAX_S         = 20.0
    OVERLAP_S     = 0.40
    PARTIAL_EVERY_S = 1.5
    FRAME         = 320

    PAUSE_SAMP    = int(PAUSE_S         * SR)
    MIN_SAMP      = int(MIN_S           * SR)
    MAX_SAMP      = int(MAX_S           * SR)
    OVERLAP_SAMP  = int(OVERLAP_S       * SR)
    PARTIAL_SAMP  = int(PARTIAL_EVERY_S * SR)

    def __init__(self):
        self._buf           = np.empty(0, dtype=np.float32)
        self._silence       = 0
        self._since_partial = 0
        self._lock          = threading.Lock()

    def push(self, samples: np.ndarray) -> None:
        with self._lock:
            for start in range(0, len(samples), self.FRAME):
                frame = samples[start:start + self.FRAME]
                rms   = float(np.sqrt(np.mean(frame ** 2)))
                self._silence = (self._silence + len(frame)) if rms < self.RMS_THRESH else 0

            self._buf = np.concatenate((self._buf, samples))
            self._since_partial += len(samples)
            buf_len = len(self._buf)

            if (self._silence >= self.PAUSE_SAMP and buf_len >= self.MIN_SAMP) \
                    or buf_len >= self.MAX_SAMP:
                self._emit(True)
            elif self._since_partial >= self.PARTIAL_SAMP and buf_len >= self.MIN_SAMP:
                self._emit(False)

    def _emit(self, is_final: bool) -> None:
        chunk = self._buf.copy()
        self._since_partial = 0
        if is_final:
            overlap   = min(self.OVERLAP_SAMP, len(self._buf))
            self._buf = self._buf[-overlap:].copy() if overlap else np.empty(0, dtype=np.float32)
            self._silence = max(0, self._silence - overlap)
        from state import shared_state
        try:
            shared_state.audio_queue.put_nowait((chunk, is_final))
        except queue.Full:
            logger.warning("Audio queue full — chunk dropped")

    def clear(self) -> None:
        with self._lock:
            self._buf           = np.empty(0, dtype=np.float32)
            self._silence       = 0
            self._since_partial = 0


_acc = _SmartAccumulator()
def _push_audio(samples: np.ndarray) -> None: _acc.push(samples)
def _clear_audio_buf() -> None: _acc.clear()


# ---------------------------------------------------------------------------
# whisper.cpp server (Vulkan) lifecycle
# ---------------------------------------------------------------------------

_server_proc = None


def _find_model() -> str:
    for name in _MODEL_CANDIDATES:
        p = os.path.join(MODELS_DIR, name)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(
        f"No se encontro ningun modelo en {MODELS_DIR}\n"
        "El instalador/lanzador debe descargar ggml-large-v3-turbo.bin"
    )


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _start_whisper_server() -> None:
    global _server_proc
    if not os.path.exists(WCPP_EXE):
        raise FileNotFoundError(f"No se encontro whisper-server.exe en {WCPP_DIR}")

    model = _find_model()
    print(f"   Modelo STT : {os.path.basename(model)}")
    print(f"   Backend    : Vulkan (GPU)")

    _server_proc = subprocess.Popen(
        [WCPP_EXE, "-m", model, "--host", "127.0.0.1", "--port", str(WS_STT),
         "-t", "4", "-fa"],
        cwd=WCPP_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    atexit.register(_stop_whisper_server)

    print("   Cargando modelo en la GPU (puede tardar ~10-30 s la 1a vez)...", flush=True)
    for _ in range(120):                       # up to ~60 s
        if _port_open(WS_STT):
            # give it a moment to finish model load after the socket opens
            for _ in range(40):
                try:
                    requests.get(f"http://127.0.0.1:{WS_STT}/", timeout=1)
                    return
                except Exception:
                    time.sleep(0.5)
            return
        if _server_proc.poll() is not None:
            raise RuntimeError("whisper-server termino inesperadamente "
                               "(driver Vulkan/AMD actualizado?)")
        time.sleep(0.5)
    raise RuntimeError("whisper-server no respondio a tiempo")


def _stop_whisper_server() -> None:
    global _server_proc
    if _server_proc and _server_proc.poll() is None:
        try:
            _server_proc.terminate()
            _server_proc.wait(timeout=5)
        except Exception:
            try:
                _server_proc.kill()
            except Exception:
                pass
    _server_proc = None


# ---------------------------------------------------------------------------
# Model loading
# ---------------------------------------------------------------------------

def _load_models():
    from transcriber import Transcriber
    from translator  import Translator

    banner = "=" * 54
    print(f"\n{banner}\n   Interpreter App — Legion Go (Vulkan)\n{banner}")

    print("\n[1/2]  whisper.cpp server (Vulkan, GPU AMD)...")
    _start_whisper_server()
    transcriber = Transcriber(f"http://127.0.0.1:{WS_STT}")
    print("       OK\n")

    print("[2/2]  MarianMT tc-big  EN -> ES  (CPU)...")
    translator = Translator()
    translator.load()
    print("       OK\n")
    return transcriber, translator


# ---------------------------------------------------------------------------
# Processing loop
# ---------------------------------------------------------------------------

def _norm(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def _shared_dir() -> str:
    from state import shared_state
    return shared_state.get_lang_direction()


def _translate(transcriber, translator, chunk, text, language, fast: bool) -> str:
    direction  = _shared_dir()
    need_to_en = (direction == "es-en") or (direction == "auto" and language != "en")
    need_to_es = (direction == "en-es") or (direction == "auto" and language == "en")
    if need_to_en:
        return transcriber.translate_to_english(chunk, fast=fast)
    if need_to_es:
        return translator.translate(text, "en", fast=fast)
    return text


def _processing_loop(transcriber, translator) -> None:
    from state import shared_state
    logger.info("Processing loop started")
    last_norm = ""
    while True:
        if not shared_state.is_running.is_set():
            last_norm = ""
            _drain(shared_state.audio_queue)
            _clear_audio_buf()
            shared_state.clear_partial()
            shared_state.is_running.wait(timeout=0.5)
            continue
        if shared_state.is_paused.is_set():
            time.sleep(0.3)
            continue
        try:
            item = shared_state.audio_queue.get(timeout=0.5)
        except queue.Empty:
            continue

        chunk, is_final = item
        if not is_final and not shared_state.audio_queue.empty():
            continue

        try:
            text, language = transcriber.transcribe(chunk, fast=not is_final)
        except Exception:
            logger.exception("Transcription failed")
            continue
        if not text or len(text) < 2:
            continue

        try:
            translation = _translate(transcriber, translator, chunk, text, language,
                                     fast=not is_final)
        except Exception:
            logger.exception("Translation failed")
            translation = text

        if not is_final:
            shared_state.set_partial(text, translation, language)
            continue

        norm = _norm(text)
        if norm and (norm == last_norm or norm in last_norm or last_norm in norm) \
                and abs(len(norm) - len(last_norm)) < 8:
            shared_state.clear_partial()
            continue
        last_norm = norm

        logger.info("[%s] FINAL: %s", language, text[:80])
        if translation:
            shared_state.add_result(text, translation, language)
        shared_state.clear_partial()


def _drain(q: queue.Queue) -> None:
    while True:
        try:
            q.get_nowait()
        except queue.Empty:
            break


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    from state import shared_state
    from ui    import build_ui, _JS as _INTERPRETER_JS, _CSS as _INTERPRETER_CSS
    import gradio as gr

    shared_state.set_status("loading")
    transcriber, translator = _load_models()
    shared_state.set_status("idle")

    threading.Thread(
        target=_processing_loop, args=(transcriber, translator),
        name="ProcessingThread", daemon=True,
    ).start()

    app = FastAPI(title="Interpreter App — Legion Go")
    app.add_middleware(_InjectAssets)

    @app.get("/interpreter.js")
    async def serve_js():
        return Response(content=_INTERPRETER_JS, media_type="application/javascript")

    @app.get("/interpreter.css")
    async def serve_css():
        return Response(content=_INTERPRETER_CSS, media_type="text/css")

    @app.post("/api/audio")
    async def receive_audio(request: Request):
        if not shared_state.is_running.is_set() or shared_state.is_paused.is_set():
            return JSONResponse({"ok": True})
        body = await request.body()
        if body:
            samples = np.frombuffer(body, dtype=np.float32).copy()
            if samples.size:
                _push_audio(samples)
        return JSONResponse({"ok": True})

    @app.post("/api/control")
    async def api_control(request: Request):
        try:
            data = await request.json()
        except Exception:
            return JSONResponse({"error": "invalid json"}, status_code=400)
        action = data.get("action", "")
        if action == "start":
            _clear_audio_buf()
            shared_state.is_running.set()
            shared_state.is_paused.clear()
            shared_state.set_status("active")
            shared_state.start_timer()
        elif action == "pause":
            shared_state.is_paused.set()
            shared_state.set_status("paused")
            shared_state.pause_timer()
        elif action == "resume":
            shared_state.is_paused.clear()
            shared_state.set_status("active")
            shared_state.start_timer()
        elif action == "stop":
            shared_state.is_running.clear()
            shared_state.is_paused.clear()
            shared_state.set_status("stopped")
            shared_state.pause_timer()
            _clear_audio_buf()
        else:
            return JSONResponse({"error": f"unknown action: {action}"}, status_code=400)
        return JSONResponse({"ok": True, "status": shared_state.get_status()})

    demo = build_ui(transcriber, translator)
    gr.mount_gradio_app(app, demo, path="/")

    print("=" * 54)
    print(f"   Opening:  http://localhost:{UI_PORT}")
    print("   Stop with Ctrl+C")
    print("=" * 54 + "\n")

    webbrowser.open(f"http://localhost:{UI_PORT}/?__theme=light")
    try:
        uvicorn.run(app, host="127.0.0.1", port=UI_PORT, log_level="warning")
    finally:
        _stop_whisper_server()


if __name__ == "__main__":
    main()
