from ground.frame import FRAME_SIZE, SYNC, FrameError, Telemetry, parse_telemetry


class FrameReader:
    """Junta bytes del puerto serie y devuelve las tramas completas y válidas."""

    def __init__(self):
        self._buffer = bytearray()
        self.errors = 0

    def feed(self, data: bytes) -> list[Telemetry]:
        self._buffer += data
        frames = []
        while True:
            start = self._buffer.find(SYNC)
            if start == -1:
                del self._buffer[:-1]
                break
            del self._buffer[:start]
            if len(self._buffer) < FRAME_SIZE:
                break
            candidate = bytes(self._buffer[:FRAME_SIZE])
            try:
                frames.append(parse_telemetry(candidate))
                del self._buffer[:FRAME_SIZE]
            except FrameError:
                self.errors += 1
                del self._buffer[:1]
        return frames