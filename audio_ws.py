"""
WebSocket endpoint for browser-side audio.

The browser calls getDisplayMedia(), extracts the audio track,
resamples it to 16 kHz mono via AudioContext, and streams
Float32 PCM chunks here over WebSocket.

The interpreter's microphone is never accessed.
"""

import logging
import queue
from typing import Optional

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect

from state import shared_state

logger = logging.getLogger(__name__)

_CHUNK_SAMPLES = 16_000 * 4      # 4-second window for Whisper
_active_ws: Optional[WebSocket] = None


class _Accumulator:
    """Assembles ~0.25 s browser chunks into 4-second Whisper chunks."""

    def __init__(self) -> None:
        self._buf = np.empty(0, dtype=np.float32)

    def push(self, samples: np.ndarray) -> None:
        self._buf = np.concatenate((self._buf, samples))
        while len(self._buf) >= _CHUNK_SAMPLES:
            chunk = self._buf[:_CHUNK_SAMPLES].copy()
            self._buf = self._buf[_CHUNK_SAMPLES:]
            try:
                shared_state.audio_queue.put_nowait(chunk)
            except queue.Full:
                logger.warning("Audio queue full – dropping chunk")

    def clear(self) -> None:
        self._buf = np.empty(0, dtype=np.float32)


_acc = _Accumulator()


async def handle_websocket(websocket: WebSocket) -> None:
    global _active_ws

    if _active_ws is not None:
        await websocket.close(code=1008, reason="Session already active")
        return

    await websocket.accept()
    _active_ws = websocket
    _acc.clear()
    logger.info("Browser audio stream connected")

    try:
        while True:
            data = await websocket.receive_bytes()

            if not shared_state.is_running.is_set() or shared_state.is_paused.is_set():
                continue

            samples = np.frombuffer(data, dtype=np.float32).copy()
            if samples.size:
                _acc.push(samples)

    except WebSocketDisconnect:
        logger.info("Browser audio stream disconnected")
    except Exception:
        logger.exception("Audio WebSocket error")
    finally:
        _active_ws = None
        _acc.clear()
