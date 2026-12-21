import struct
from dataclasses import dataclass

from ground.crc import crc16

SYNC = b"\xaa\x55"
PROTOCOL_VERSION = 1
HEADER_SIZE = 5  # SYNC (2) + VER + TYPE + LEN
CRC_SIZE = 2

TYPE_TELEMETRY = 0x01
TYPE_ACK = 0x11
TYPE_NAK = 0x12

TELEMETRY_FORMAT = "<HIHHhBBBB"
TELEMETRY_LEN = 16

# bits del campo flags
FLAG_IN_SUN = 0x01
FLAG_RTC_OK = 0x02
FLAG_PANEL_AUTO = 0x04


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
    rtc_ok: bool = False  # True: timestamp es UTC y temp_c es válida
    panel_auto: bool = False


@dataclass
class Ack:
    command: str


@dataclass
class Nak:
    reason: str


def frame_size(payload_len: int) -> int:
    return HEADER_SIZE + payload_len + CRC_SIZE


def parse_frame(frame: bytes) -> tuple[int, bytes]:
    """Valida el encuadre de cualquier trama y devuelve (TYPE, PAYLOAD)."""
    if len(frame) < HEADER_SIZE + CRC_SIZE:
        raise FrameError(f"frame too short: {len(frame)} bytes")
    if frame[0:2] != SYNC:
        raise FrameError("bad sync")
    payload_len = frame[4]
    if len(frame) != frame_size(payload_len):
        raise FrameError(f"expected {frame_size(payload_len)} bytes, got {len(frame)}")

    crc_start = HEADER_SIZE + payload_len
    received_crc = int.from_bytes(frame[crc_start:], "little")
    if crc16(frame[2:crc_start]) != received_crc:
        raise FrameError("CRC mismatch")

    if frame[2] != PROTOCOL_VERSION:
        raise FrameError(f"unknown version {frame[2]}")
    return frame[3], frame[HEADER_SIZE:crc_start]


def parse_telemetry_payload(payload: bytes) -> Telemetry:
    if len(payload) != TELEMETRY_LEN:
        raise FrameError(f"telemetry payload must be {TELEMETRY_LEN} bytes, got {len(payload)}")
    seq, timestamp, light, battery, temp, mode, rate, servo, flags = struct.unpack(TELEMETRY_FORMAT, payload)
    return Telemetry(
        seq=seq,
        timestamp=timestamp,
        light=light,
        battery_pct=battery / 10,
        temp_c=temp / 10,
        mode=mode,
        rate=rate,
        servo=servo,
        in_sun=bool(flags & FLAG_IN_SUN),
        rtc_ok=bool(flags & FLAG_RTC_OK),
        panel_auto=bool(flags & FLAG_PANEL_AUTO),
    )


def decode_frame(frame: bytes) -> Telemetry | Ack | Nak:
    """Valida la trama y la convierte en el objeto que corresponde a su TYPE."""
    frame_type, payload = parse_frame(frame)
    if frame_type == TYPE_TELEMETRY:
        return parse_telemetry_payload(payload)
    if frame_type == TYPE_ACK:
        return Ack(payload.decode("ascii"))
    if frame_type == TYPE_NAK:
        return Nak(payload.decode("ascii"))
    raise FrameError(f"unexpected frame type 0x{frame_type:02X}")


def parse_telemetry(frame: bytes) -> Telemetry:
    result = decode_frame(frame)
    if not isinstance(result, Telemetry):
        raise FrameError("not a telemetry frame")
    return result


def encode_frame(frame_type: int, payload: bytes) -> bytes:
    """Lo inverso de parse_frame: arma una trama completa (SYNC, cabecera, payload, CRC)."""
    body = bytes([PROTOCOL_VERSION, frame_type, len(payload)]) + payload
    return SYNC + body + crc16(body).to_bytes(CRC_SIZE, "little")
