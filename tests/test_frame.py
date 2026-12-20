import pytest

from ground.frame import FrameError, parse_telemetry

# trama de ejemplo de docs/protocol.md
EXAMPLE = bytes.fromhex("AA 55 01 01 10 01 00 2A 00 00 00 52 03 D5 02 00 00 00 00 00 01 D7 B0")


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