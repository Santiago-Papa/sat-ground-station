import pytest

from ground.crc import crc16
from ground.frame import Ack, FrameError, Nak, decode_frame, parse_telemetry

# trama de ejemplo de docs/protocol.md
EXAMPLE = bytes.fromhex("AA 55 01 01 10 01 00 2A 00 00 00 52 03 D5 02 00 00 00 00 00 01 D7 B0")

ACK_EXAMPLE = bytes.fromhex("AA 55 01 11 0C 53 45 54 5F 52 41 54 45 20 4C 4F 57 E7 A3")
NAK_EXAMPLE = bytes.fromhex("AA 55 01 12 0B 62 61 74 74 65 72 79 5F 6C 6F 77 75 59")

def with_header(ver=1, frame_type=0x01):
    """Arma una trama válida (con CRC correcto) cambiando VER o TYPE."""
    body = bytes([ver, frame_type, 16]) + EXAMPLE[5:21]
    return b"\xaa\x55" + body + crc16(body).to_bytes(2, "little")


def test_parse_example_frame():
    t = parse_telemetry(EXAMPLE)
    assert t.seq == 1
    assert t.timestamp == 42
    assert t.light == 850
    assert t.battery_pct == 72.5
    assert t.temp_c == 0.0
    assert t.mode == 0
    assert t.rate == 0
    assert t.servo == 0
    assert t.in_sun is True


def test_bad_crc_is_rejected():
    corrupted = bytearray(EXAMPLE)
    corrupted[11] ^= 0xFF  # rompemos un byte de la luz, como haría el ruido
    with pytest.raises(FrameError):
        parse_telemetry(bytes(corrupted))


def test_truncated_frame_is_rejected():
    with pytest.raises(FrameError):
        parse_telemetry(EXAMPLE[:15])  # solo llegaron 15 de 23 bytes

def test_bad_sync_is_rejected():
    broken = bytearray(EXAMPLE)
    broken[0] = 0x00  # no empieza con AA 55
    with pytest.raises(FrameError):
        parse_telemetry(bytes(broken))


def test_unknown_version_is_rejected():
    with pytest.raises(FrameError):
        parse_telemetry(with_header(ver=2))


def test_unknown_type_is_rejected():
    with pytest.raises(FrameError):
        parse_telemetry(with_header(frame_type=0x99))

def test_decode_ack_example():
    assert decode_frame(ACK_EXAMPLE) == Ack("SET_RATE LOW")


def test_decode_nak_example():
    assert decode_frame(NAK_EXAMPLE) == Nak("battery_low")