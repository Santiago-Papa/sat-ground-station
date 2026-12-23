import time
from collections import deque
from dataclasses import dataclass

from ground.frame import HEADER_SIZE, SYNC, Ack, FrameError, Nak, Telemetry, decode_frame, frame_size

RAW_LOG_SIZE = 50  # últimas tramas crudas que se guardan


@dataclass
class RawFrame:
    """Los bytes de una trama válida, tal como llegaron por el cable."""
    id: int
    received_at: float
    data: bytes


class FrameReader:
    """Junta bytes del puerto serie y devuelve las tramas completas y válidas."""

    def __init__(self):
        self._buffer = bytearray()
        self.errors = 0
        self.raw_log: deque[RawFrame] = deque(maxlen=RAW_LOG_SIZE)
        self._next_id = 1

    def feed(self, data: bytes) -> list[Telemetry | Ack | Nak]:
        self._buffer += data
        frames = []
        while True:
            start = self._buffer.find(SYNC)
            if start == -1:
                del self._buffer[:-1]
                break
            del self._buffer[:start]
            if len(self._buffer) < HEADER_SIZE:
                break
            size = frame_size(self._buffer[4])
            if len(self._buffer) < size:
                break
            candidate = bytes(self._buffer[:size])
            try:
                frames.append(decode_frame(candidate))
                self.raw_log.append(RawFrame(self._next_id, time.time(), candidate))
                self._next_id += 1
                del self._buffer[:size]
            except FrameError:
                self.errors += 1
                del self._buffer[:1]
        return frames
