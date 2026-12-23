"""Explica una trama byte por byte, para mostrarla en crudo en el panel.

frame.py decodifica para usar los datos. Este módulo decodifica para mostrarlos:
devuelve cada campo con sus bytes tal como viajaron por el cable y qué significan.
"""

import struct
from datetime import datetime, timezone

from ground.frame import (
    FLAG_IN_SUN,
    FLAG_PANEL_AUTO,
    FLAG_RTC_OK,
    HEADER_SIZE,
    TYPE_ACK,
    TYPE_NAK,
    TYPE_TELEMETRY,
    parse_frame,
)
from ground.live import MODES, RATES

TYPE_NAMES = {TYPE_TELEMETRY: "TELEMETRY", TYPE_ACK: "ACK", TYPE_NAK: "NAK"}
FLAG_NAMES = {FLAG_IN_SUN: "IN_SUN", FLAG_RTC_OK: "RTC_OK", FLAG_PANEL_AUTO: "PANEL_AUTO"}

# (nombre, formato de struct) en el orden de la sección 5 de docs/protocol.md
TELEMETRY_FIELDS = [
    ("seq", "H"),
    ("timestamp", "I"),
    ("light", "H"),
    ("battery", "H"),
    ("temp", "h"),
    ("mode", "B"),
    ("rate", "B"),
    ("servo", "B"),
    ("flags", "B"),
]


def to_hex(data: bytes) -> str:
    return data.hex(" ").upper()


def describe(name: str, value: int, rtc_ok: bool) -> str:
    """Traduce el número crudo de un campo de telemetría a algo legible."""
    if name == "timestamp":
        if rtc_ok:
            return f"{value} → {datetime.fromtimestamp(value, timezone.utc):%H:%M:%S} UTC"
        return f"{value} s uptime"
    if name == "battery":
        return f"{value} → {value / 10:.1f} %"
    if name == "temp":
        return f"{value} → {value / 10:.1f} °C" if rtc_ok else f"{value} (no RTC)"
    if name == "mode":
        return f"{value} → {MODES.get(value, 'unknown')}"
    if name == "rate":
        return f"{value} → {RATES.get(value, 'unknown')}"
    if name == "servo":
        return f"{value}°"
    if name == "flags":
        names = [text for bit, text in FLAG_NAMES.items() if value & bit]
        return f"{value:08b} → {', '.join(names) or 'none'}"
    return str(value)


def explain_frame(frame: bytes) -> dict:
    """Separa una trama en campos: [{group, name, hex, value}, ...]. Lanza FrameError si no es válida."""
    frame_type, payload = parse_frame(frame)  # acá se verifica el CRC
    fields = []

    def add(group: str, name: str, data: bytes, value: str) -> None:
        fields.append({"group": group, "name": name, "hex": to_hex(data), "value": value})

    type_name = TYPE_NAMES.get(frame_type, "unknown")
    add("sync", "SYNC", frame[0:2], "start of frame")
    add("header", "VER", frame[2:3], str(frame[2]))
    add("header", "TYPE", frame[3:4], type_name)
    add("header", "LEN", frame[4:5], f"{frame[4]} bytes")

    if frame_type == TYPE_TELEMETRY:
        rtc_ok = bool(payload[-1] & FLAG_RTC_OK)  # flags es el último byte
        offset = 0
        for name, fmt in TELEMETRY_FIELDS:
            data = payload[offset:offset + struct.calcsize("<" + fmt)]
            (value,) = struct.unpack("<" + fmt, data)
            add("payload", name, data, describe(name, value, rtc_ok))
            offset += len(data)
    else:
        add("payload", "text (ASCII)", payload, payload.decode("ascii", errors="replace"))

    crc = frame[HEADER_SIZE + len(payload):]
    add("crc", "CRC16", crc, f"0x{int.from_bytes(crc, 'little'):04X} OK")
    return {"type": type_name, "size": len(frame), "hex": to_hex(frame), "fields": fields}
