from ground.stream import FrameReader

EXAMPLE = bytes.fromhex("AA 55 01 01 10 01 00 2A 00 00 00 52 03 D5 02 00 00 00 00 00 01 D7 B0")

ACK_EXAMPLE = bytes.fromhex("AA 55 01 11 0C 53 45 54 5F 52 41 54 45 20 4C 4F 57 E7 A3")


def test_one_complete_frame():
    reader = FrameReader()
    frames = reader.feed(EXAMPLE)
    assert len(frames) == 1
    assert frames[0].seq == 1


def test_frame_split_in_two_reads():
    reader = FrameReader()
    assert reader.feed(EXAMPLE[:10]) == []
    frames = reader.feed(EXAMPLE[10:])
    assert len(frames) == 1


def test_garbage_before_frame_is_skipped():
    reader = FrameReader()
    frames = reader.feed(b"hola, me reinicie\n" + EXAMPLE)
    assert len(frames) == 1


def test_two_frames_in_one_read():
    reader = FrameReader()
    frames = reader.feed(EXAMPLE + EXAMPLE)
    assert len(frames) == 2


def test_corrupted_frame_is_dropped_and_reader_resyncs():
    corrupted = bytearray(EXAMPLE)
    corrupted[11] ^= 0xFF
    reader = FrameReader()
    frames = reader.feed(bytes(corrupted) + EXAMPLE)
    assert len(frames) == 1
    assert reader.errors == 1


def test_sync_split_across_reads():
    reader = FrameReader()
    assert reader.feed(b"xx" + EXAMPLE[:1]) == []
    assert len(reader.feed(EXAMPLE[1:])) == 1

def test_mixed_telemetry_and_ack():
    reader = FrameReader()
    frames = reader.feed(EXAMPLE + ACK_EXAMPLE + EXAMPLE)
    assert [type(f).__name__ for f in frames] == ["Telemetry", "Ack", "Telemetry"]
    assert frames[1].command == "SET_RATE LOW"