"""
Interpreter App — entry point.

Audio transport: browser ScriptProcessor → fetch POST /api/audio (every 250 ms)
No WebSocket, no extra ports, no CORS complexity.
Everything runs on a single FastAPI app at port 7860.
"""

import logging
import queue
import threading
import time
import webbrowser

import numpy as np
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware

UI_PORT = 7860

# ---------------------------------------------------------------------------
# HTML middleware — injects /interpreter.css + /interpreter.js into every page
# (css= and theme= are launch()-only in Gradio 6, so we inject the stylesheet
#  ourselves to guarantee it loads under gr.mount_gradio_app)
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
                b'<script src="/interpreter.js"></script>'
                b"</head>"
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

# Silence harmless WinError 10054 spam from ProactorEventLoop when the browser
# / telemetry connections reset — they are not application errors.
logging.getLogger("asyncio").setLevel(logging.CRITICAL)

# ---------------------------------------------------------------------------
# Smart audio accumulator — live partials + larger final paragraphs
#
# Two kinds of chunks are emitted onto the queue as (audio, is_final):
#
#   • PARTIAL (is_final=False): every ~1.5 s while the speaker is talking, a
#     snapshot of the growing buffer is sent. It is transcribed fast (beam 1)
#     and shown as a live, provisional caption that updates in place.
#
#   • FINAL (is_final=True): when a real sentence pause (≥1.0 s) is detected
#     OR the buffer reaches MAX_S, the full paragraph is sent, transcribed
#     accurately (beam 5), and committed as a permanent card.
#
# Result: the user sees the idea forming in real time, and finals are larger
# paragraphs that don't cut mid-thought.
# ---------------------------------------------------------------------------

class _SmartAccumulator:
    SR            = 16_000
    RMS_THRESH    = 0.010    # RMS below this = silence
    PAUSE_S       = 1.00     # pause that ends a paragraph (longer → bigger paragraphs)
    MIN_S         = 1.0      # minimum audio before any emit
    MAX_S         = 22.0     # hard cap on a single paragraph
    OVERLAP_S     = 0.40     # tail kept as context for the next paragraph
    PARTIAL_EVERY_S = 1.5    # cadence of live partial snapshots
    FRAME         = 320      # ~20 ms energy frame

    PAUSE_SAMP    = int(PAUSE_S         * SR)
    MIN_SAMP      = int(MIN_S           * SR)
    MAX_SAMP      = int(MAX_S           * SR)
    OVERLAP_SAMP  = int(OVERLAP_S       * SR)
    PARTIAL_SAMP  = int(PARTIAL_EVERY_S * SR)

    def __init__(self):
        self._buf            = np.empty(0, dtype=np.float32)
        self._silence        = 0    # consecutive silent samples
        self._since_partial  = 0    # samples accumulated since last partial
        self._lock           = threading.Lock()

    def push(self, samples: np.ndarray) -> None:
        with self._lock:
            for start in range(0, len(samples), self.FRAME):
                frame = samples[start : start + self.FRAME]
                rms   = float(np.sqrt(np.mean(frame ** 2)))
                self._silence = (self._silence + len(frame)) if rms < self.RMS_THRESH else 0

            self._buf = np.concatenate((self._buf, samples))
            self._since_partial += len(samples)
            buf_len = len(self._buf)

            pause_ready = self._silence >= self.PAUSE_SAMP and buf_len >= self.MIN_SAMP
            max_reached = buf_len >= self.MAX_SAMP

            if pause_ready or max_reached:
                self._emit(is_final=True)
            elif self._since_partial >= self.PARTIAL_SAMP and buf_len >= self.MIN_SAMP:
                # Live snapshot — speaker is still talking
                self._emit(is_final=False)

    def _emit(self, is_final: bool) -> None:        # called with _lock held
        chunk = self._buf.copy()
        self._since_partial = 0
        if is_final:
            overlap       = min(self.OVERLAP_SAMP, len(self._buf))
            self._buf     = self._buf[-overlap:].copy() if overlap else np.empty(0, dtype=np.float32)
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


def _push_audio(samples: np.ndarray) -> None:
    _acc.push(samples)


def _clear_audio_buf() -> None:
    _acc.clear()

# ---------------------------------------------------------------------------
# Model loading
# ---------------------------------------------------------------------------

def _print_gpu_info() -> None:
    import torch
    banner = "=" * 54
    print(f"\n{banner}\n   Interpreter App")
    if torch.cuda.is_available():
        name = torch.cuda.get_device_name(0)
        vram = torch.cuda.get_device_properties(0).total_memory / 1024 ** 3
        print(f"   GPU : {name}  ({vram:.1f} GB VRAM)")
    else:
        print("   GPU : Not detected - CPU mode (slow)")
    print(banner)


def _load_models():
    from transcriber import Transcriber
    from translator  import Translator
    _print_gpu_info()
    print("\n[1/2]  Whisper large-v3  (CUDA float16, ~3 GB VRAM)...")
    transcriber = Transcriber()
    transcriber.load()
    print("       OK\n")
    print("[2/2]  MarianMT tc-big  EN -> ES  (CUDA fp16, ~1 GB VRAM)...")
    translator = Translator()
    translator.load()
    print("       OK\n")
    return transcriber, translator

# ---------------------------------------------------------------------------
# Processing loop  (daemon thread: audio_queue → Whisper → MarianMT)
# ---------------------------------------------------------------------------

def _norm(text: str) -> str:
    """Normalize for duplicate comparison: lowercase, strip punctuation/space."""
    return "".join(c for c in text.lower() if c.isalnum())


def _translate(transcriber, translator, chunk, text, language, fast: bool) -> str:
    """Route translation. ES→EN uses Whisper (great); EN→ES uses MarianMT."""
    direction  = shared_state_dir()
    need_to_en = (direction == "es-en") or (direction == "auto" and language != "en")
    need_to_es = (direction == "en-es") or (direction == "auto" and language == "en")
    if need_to_en:
        return transcriber.translate_to_english(chunk, fast=fast)
    if need_to_es:
        return translator.translate(text, "en")
    return text


def shared_state_dir() -> str:
    from state import shared_state
    return shared_state.get_lang_direction()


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

        # Drop stale partials: if a newer item is already queued, this partial
        # is obsolete — skip it to stay real-time under load.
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
            # Live provisional caption — updates in place, not committed
            shared_state.set_partial(text, translation, language)
            continue

        # ── Final paragraph ───────────────────────────────────────────────
        norm = _norm(text)
        if norm and (norm == last_norm or norm in last_norm or last_norm in norm) \
                and abs(len(norm) - len(last_norm)) < 8:
            logger.info("Skipping duplicate final: %s", text[:50])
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
        target=_processing_loop,
        args=(transcriber, translator),
        name="ProcessingThread",
        daemon=True,
    ).start()

    # ── FastAPI app (single port 7860, no separate WS server) ────────────────
    app = FastAPI(title="Interpreter App")
    app.add_middleware(_InjectAssets)

    @app.get("/interpreter.js")
    async def serve_js():
        return Response(content=_INTERPRETER_JS, media_type="application/javascript")

    @app.get("/interpreter.css")
    async def serve_css():
        return Response(content=_INTERPRETER_CSS, media_type="text/css")

    # Audio chunks arrive here every ~250 ms from the browser ScriptProcessor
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
    uvicorn.run(app, host="127.0.0.1", port=UI_PORT, log_level="warning")


if __name__ == "__main__":
    main()
