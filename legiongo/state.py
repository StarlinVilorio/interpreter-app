import threading
import queue
import time
from typing import List, Optional, Tuple


class AppState:
    MAX_RESULTS = 20

    def __init__(self):
        self.is_running = threading.Event()
        self.is_paused = threading.Event()

        self.audio_queue: queue.Queue = queue.Queue()

        self._results: List[Tuple[str, str, str]] = []
        self._results_lock = threading.Lock()

        self._status = "idle"
        self._status_lock = threading.Lock()

        self._session_start_time: float = 0.0
        self._session_elapsed: float = 0.0
        self._timer_lock = threading.Lock()

        # "auto" | "es-en" | "en-es"
        self._lang_direction: str = "auto"
        self._lang_lock = threading.Lock()

        # Live (provisional) caption being spoken right now: (orig, trans, lang) or None
        self._partial: Optional[Tuple[str, str, str]] = None
        self._partial_lock = threading.Lock()

    # --- Results ---

    def add_result(self, original: str, translation: str, language: str) -> None:
        with self._results_lock:
            self._results.append((original, translation, language))
            if len(self._results) > self.MAX_RESULTS:
                self._results = self._results[-self.MAX_RESULTS:]

    def get_results(self) -> List[Tuple[str, str, str]]:
        with self._results_lock:
            return list(self._results)

    def clear_results(self) -> None:
        with self._results_lock:
            self._results.clear()

    # --- Live partial caption ---

    def set_partial(self, original: str, translation: str, language: str) -> None:
        with self._partial_lock:
            self._partial = (original, translation, language)

    def get_partial(self) -> Optional[Tuple[str, str, str]]:
        with self._partial_lock:
            return self._partial

    def clear_partial(self) -> None:
        with self._partial_lock:
            self._partial = None

    # --- Status ---

    def set_status(self, status: str) -> None:
        with self._status_lock:
            self._status = status

    def get_status(self) -> str:
        with self._status_lock:
            return self._status

    # --- Session timer ---

    def start_timer(self) -> None:
        """Start or resume the timer from the current elapsed position."""
        with self._timer_lock:
            self._session_start_time = time.time() - self._session_elapsed

    def pause_timer(self) -> None:
        """Freeze the timer and store how much has elapsed."""
        with self._timer_lock:
            if self._session_start_time > 0:
                self._session_elapsed = time.time() - self._session_start_time
            self._session_start_time = 0.0

    def reset_timer(self) -> None:
        with self._timer_lock:
            self._session_start_time = 0.0
            self._session_elapsed = 0.0

    def get_elapsed(self) -> float:
        with self._timer_lock:
            if self._session_start_time > 0:
                return time.time() - self._session_start_time
            return self._session_elapsed

    # --- Language direction ---

    def set_lang_direction(self, direction: str) -> None:
        with self._lang_lock:
            self._lang_direction = direction

    def get_lang_direction(self) -> str:
        with self._lang_lock:
            return self._lang_direction


shared_state = AppState()
