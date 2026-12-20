from ground.crc import crc16


def test_check_value():
    assert crc16(b"123456789") == 0x29B1

def test_example_frame_from_protocol():
    frame = bytes.fromhex("AA 55 01 01 10 01 00 2A 00 00 00 52 03 D5 02 00 00 00 00 00 01 D7 B0")
    # el CRC cubre desde VER hasta el final del payload: bytes 2 a 20
    assert crc16(frame[2:21]) == 0xB0D7