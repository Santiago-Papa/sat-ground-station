"""La estación terrena: une el enlace (placa o simulador), el FrameReader y el estado."""

import threading
import time
from collections import deque
from collections.abc import Callable

from ground.frame import Ack, Nak, Telemetry
from ground.stream import FrameReader

HISTORY_SIZE = 300  # últimas tramas de telemetría que se guardan
RECONNECT_S = 2.0   # cada cuánto reintentar si se cae el enlace


class GroundStation:
    def __init__(self, link, reopen: Callable[[], object] | None = None, link_timeout_s: float = 10.0):
        self.link = link
        self.reopen = reopen  # cómo volver a abrir el enlace si se cae (None = no reintentar)
        self.reconnects = 0
        self.link_timeout_s = link_timeout_s
        self.reader = FrameReader()
        self.latest: Telemetry | None = None
        self.history: deque[Telemetry] = deque(maxlen=HISTORY_SIZE)
        self.frames_received = 0
        self.lost_frames = 0
        self._last_rx = 0.0
        self._replies: deque[Ack | Nak] = deque()
        self._reply_ready = threading.Condition()
        self._command_lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None

    # --- ciclo de vida -------------------------------------------------
    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._receive_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self.link.close()
        if self._thread:
            self._thread.join(timeout=2)

    # --- recepción (hilo aparte) ---------------------------------------
    def _receive_loop(self) -> None:
        while self._running:
            try:
                data = self.link.read(self.link.in_waiting or 1)
            except Exception:
                if not self._running or self.reopen is None:
                    break  # nos pidieron parar, o no sabemos reconectar
                self._reconnect()  # se desenchufó la placa: reintentar
                continue
            for frame in self.reader.feed(data):
                self._handle(frame)

    def _reconnect(self) -> None:
        try:
            self.link.close()
        except Exception:
            pass
        while self._running:
            time.sleep(RECONNECT_S)
            try:
                self.link = self.reopen()
                self.reconnects += 1
                return
            except Exception:
                pass  # todavía no volvió: seguir esperando

    def _handle(self, frame: Telemetry | Ack | Nak) -> None:
        self._last_rx = time.monotonic()
        if isinstance(frame, Telemetry):
            if self.latest is not None:
                gap = (frame.seq - self.latest.seq - 1) % 65536
                if gap < 1000:  # un salto enorme = el satélite se reinició, no pérdida
                    self.lost_frames += gap
            self.latest = frame
            self.history.append(frame)
            self.frames_received += 1
        else:
            with self._reply_ready:
                self._replies.append(frame)
                self._reply_ready.notify()

    # --- estado --------------------------------------------------------
    @property
    def link_ok(self) -> bool:
        """Pérdida de señal: N segundos sin recibir ninguna trama."""
        return self._last_rx > 0 and time.monotonic() - self._last_rx < self.link_timeout_s

    # --- comandos ------------------------------------------------------
    def send_command(self, command: str, timeout_s: float = 3.0) -> Ack | Nak | None:
        """Manda un comando y espera su ACK/NAK. Devuelve None si no hubo respuesta."""
        with self._command_lock:  # un comando por vez, para no mezclar respuestas
            with self._reply_ready:
                self._replies.clear()
            try:
                self.link.write((command.strip().upper() + "\n").encode("ascii"))
            except Exception:
                return None  # enlace caído
            with self._reply_ready:
                self._reply_ready.wait_for(lambda: self._replies, timeout=timeout_s)
                return self._replies.popleft() if self._replies else None
