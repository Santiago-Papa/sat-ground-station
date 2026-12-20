"""Satélite simulado: la misma lógica que firmware/sat_firmware, en Python.

Sirve para tests, CI y demos sin la placa. Habla el mismo protocolo (docs/protocol.md):
recibe comandos de texto y responde con tramas binarias (TELEMETRY, ACK, NAK).
"""

import struct
import time
from collections.abc import Callable

from ground.frame import TELEMETRY_FORMAT, TYPE_ACK, TYPE_NAK, TYPE_TELEMETRY, encode_frame

# Mismos valores que el firmware
SUN_THRESHOLD = 500
PHYSICS_MS = 1000
SAFE_ENTER_BATTERY = 20.0
SAFE_EXIT_BATTERY = 40.0
SOLAR_CHARGE = 5.0
BASE_DRAIN = 1.0
TX_COST = 2.0
CMD_BUF_SIZE = 64

MODE_NOMINAL, MODE_SAFE = 0, 1
RATE_HIGH, RATE_MEDIUM, RATE_LOW = 0, 1, 2
RATE_PERIOD_MS = {RATE_HIGH: 1000, RATE_MEDIUM: 2000, RATE_LOW: 5000}
RATE_NAMES = {"HIGH": RATE_HIGH, "MEDIUM": RATE_MEDIUM, "LOW": RATE_LOW}

STEP_MS = 100  # resolución del reloj simulado


def orbit_light(t_s: float) -> int:
    """Órbita de 90 s: 60 s al sol (luz 850) y 30 s en eclipse (luz 150)."""
    return 850 if t_s % 90 < 60 else 150


class SimulatedSatellite:
    def __init__(self, battery: float = 80.0, light_fn: Callable[[float], int] = orbit_light):
        self.battery = battery
        self.light_fn = light_fn
        self.light = 0
        self.in_sun = False
        self.mode = MODE_NOMINAL
        self.rate = RATE_MEDIUM
        self.seq = 0
        self.now_ms = 0
        self._last_physics = 0
        self._last_report = 0

    # --- reloj ---------------------------------------------------------
    def advance(self, ms: int) -> bytes:
        """Avanza el reloj simulado y devuelve las tramas de telemetría generadas."""
        out = b""
        for _ in range(ms // STEP_MS):
            self.now_ms += STEP_MS
            if self.now_ms - self._last_physics >= PHYSICS_MS:
                self._last_physics = self.now_ms
                self._update_physics()
                self._check_modes()
            if self.now_ms - self._last_report >= RATE_PERIOD_MS[self.rate]:
                self._last_report = self.now_ms
                out += self._telemetry_frame()
        return out

    def _update_physics(self) -> None:
        self.light = self.light_fn(self.now_ms / 1000)
        self.in_sun = self.light > SUN_THRESHOLD
        tx_per_second = 1000 / RATE_PERIOD_MS[self.rate]
        consumption = BASE_DRAIN + TX_COST * tx_per_second
        solar = SOLAR_CHARGE if self.in_sun else 0.0
        self.battery = min(100.0, max(0.0, self.battery + solar - consumption))

    def _check_modes(self) -> None:
        if self.mode == MODE_NOMINAL and self.battery < SAFE_ENTER_BATTERY:
            self._enter_safe()

    def _enter_safe(self) -> None:
        self.mode = MODE_SAFE
        self.rate = RATE_LOW

    def _telemetry_frame(self) -> bytes:
        payload = struct.pack(
            TELEMETRY_FORMAT,
            self.seq,
            self.now_ms // 1000,
            self.light,
            round(self.battery * 10),
            0,  # temp: el firmware todavía no tiene RTC
            self.mode,
            self.rate,
            0,  # servo
            0x01 if self.in_sun else 0x00,
        )
        self.seq = (self.seq + 1) % 65536
        return encode_frame(TYPE_TELEMETRY, payload)

    # --- comandos ------------------------------------------------------
    def handle_command(self, cmd: str) -> bytes:
        """Procesa una línea de comando (sin el \\n) y devuelve la trama ACK o NAK."""
        if len(cmd) > CMD_BUF_SIZE - 1:
            return self._nak("too_long")
        if cmd == "PING":
            return self._ack(cmd)
        if cmd == "FORCE_SAFE":
            if self.mode != MODE_SAFE:
                self._enter_safe()
            return self._ack(cmd)
        if cmd == "CLEAR_SAFE":
            if self.mode != MODE_SAFE:
                return self._nak("not_in_safe")
            if self.battery <= SAFE_EXIT_BATTERY:
                return self._nak("battery_low")
            self.mode = MODE_NOMINAL  # el rate queda en LOW
            return self._ack(cmd)
        if cmd.startswith("SET_RATE "):
            new_rate = RATE_NAMES.get(cmd[len("SET_RATE "):])
            if new_rate is None:
                return self._nak("bad_value")
            if self.mode == MODE_SAFE and new_rate != RATE_LOW:
                return self._nak("safe_mode")
            self.rate = new_rate
            return self._ack(cmd)
        return self._nak("unknown_command")

    def _ack(self, cmd: str) -> bytes:
        return encode_frame(TYPE_ACK, cmd.encode("ascii"))

    def _nak(self, reason: str) -> bytes:
        return encode_frame(TYPE_NAK, reason.encode("ascii"))


class SimulatedSerial:
    """Se hace pasar por un serial.Serial, pero del otro lado hay un SimulatedSatellite.

    Tiene lo mismo que usa live.py (read, write, in_waiting, is_open, close, with),
    así el resto de la estación no sabe si habla con la placa o con el simulador.
    """

    def __init__(self, satellite: SimulatedSatellite | None = None, timeout: float = 1.0, speed: float = 1.0):
        self.sat = satellite or SimulatedSatellite()
        self.timeout = timeout
        self.speed = speed  # 1.0 = tiempo real; 10.0 = diez veces más rápido
        self.is_open = True
        self._outbox = bytearray()
        self._line = bytearray()
        self._last = time.monotonic()

    def _catch_up(self) -> None:
        """Avanza el satélite según el tiempo real que pasó desde la última vez."""
        now = time.monotonic()
        elapsed_ms = int((now - self._last) * 1000 * self.speed)
        steps = elapsed_ms // STEP_MS
        if steps:
            self._last += steps * STEP_MS / 1000 / self.speed
            self._outbox += self.sat.advance(steps * STEP_MS)

    @property
    def in_waiting(self) -> int:
        self._catch_up()
        return len(self._outbox)

    def read(self, size: int = 1) -> bytes:
        deadline = time.monotonic() + self.timeout
        while self.is_open:
            self._catch_up()
            if self._outbox:
                data = bytes(self._outbox[:size])
                del self._outbox[:size]
                return data
            if time.monotonic() >= deadline:
                return b""
            time.sleep(0.02)
        return b""

    def write(self, data: bytes) -> int:
        for byte in data:
            if byte == ord("\n"):
                cmd = self._line.decode("ascii", errors="replace").replace("\r", "")
                self._line.clear()
                if cmd:
                    self._outbox += self.sat.handle_command(cmd)
            else:
                self._line.append(byte)
        return len(data)

    def close(self) -> None:
        self.is_open = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
