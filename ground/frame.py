import struct
from dataclasses import dataclass
from ground.crc import crc16

TELEMETRY_FORMAT = "<HIHHhBBBB"

FRAME_SIZE = 23

SYNC = b"\xaa\x55"
PROTOCOL_VERSION = 1
TYPE_TELEMETRY = 0x01


class FrameError(Exception):
    """La trama no es válida y hay que descartarla."""


@dataclass
class Telemetry:
    seq: int
    timestamp: int
    light: int
    battery_pct: float
    temp_c: float
    mode: int
    rate: int
    servo: int
    in_sun: bool


def parse_telemetry(frame: bytes) -> Telemetry:
    if len(frame) != FRAME_SIZE:
        raise FrameError(f"expected {FRAME_SIZE} bytes, got {len(frame)}")

    received_crc = int.from_bytes(frame[21:23], "little")
    if crc16(frame[2:21]) != received_crc:
        raise FrameError("CRC mismatch")

    if len(frame) != FRAME_SIZE:
        raise FrameError(f"expected {FRAME_SIZE} bytes, got {len(frame)}")
    if frame[0:2] != SYNC:
        raise FrameError("bad sync")

    received_crc = int.from_bytes(frame[21:23], "little")
    if crc16(frame[2:21]) != received_crc:
        raise FrameError("CRC mismatch")

    if frame[2] != PROTOCOL_VERSION:
        raise FrameError(f"unknown version {frame[2]}")
    if frame[3] != TYPE_TELEMETRY:
        raise FrameError(f"unexpected frame type 0x{frame[3]:02X}")

    payload = frame[5:21]
    seq, timestamp, light, battery, temp, mode, rate, servo, flags = struct.unpack(TELEMETRY_FORMAT, payload)
    return Telemetry(
        seq=seq,
        timestamp=timestamp,
        light=light,
        battery_pct=battery/10,
        temp_c=temp / 10,
        mode=mode,
        rate=rate,
        servo=servo,
        in_sun=bool(flags & 0x01),
    )