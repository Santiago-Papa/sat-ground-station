import time

import pytest
from fastapi.testclient import TestClient

from ground.api import app
from ground.explain import TELEMETRY_FIELDS, explain_frame
from ground.frame import TELEMETRY_FORMAT, FrameError
from ground.stream import RAW_LOG_SIZE, FrameReader

# los ejemplos de docs/protocol.md
TELEMETRY = bytes.fromhex("AA 55 01 01 10 01 00 2A 00 00 00 52 03 D5 02 00 00 00 00 00 01 D7 B0")
ACK = bytes.fromhex("AA 55 01 11 0C 53 45 54 5F 52 41 54 45 20 4C 4F 57 E7 A3")


def by_name(frame):
    return {f["name"]: f for f in explain_frame(frame)["fields"]}


def test_field_table_matches_the_parser_format():
    assert "<" + "".join(fmt for _, fmt in TELEMETRY_FIELDS) == TELEMETRY_FORMAT


def test_telemetry_fields_are_explained():
    fields = by_name(TELEMETRY)
    assert fields["TYPE"]["value"] == "TELEMETRY"
    assert fields["battery"] == {"group": "payload", "name": "battery", "hex": "D5 02", "value": "725 → 72.5 %"}
    assert fields["timestamp"]["value"] == "42 s uptime"
    assert fields["flags"]["value"] == "00000001 → IN_SUN"
    assert fields["CRC16"]["value"] == "0xB0D7 OK"


@pytest.mark.parametrize("frame", [TELEMETRY, ACK])
def test_fields_cover_every_byte_in_order(frame):
    explained = explain_frame(frame)
    assert bytes.fromhex(" ".join(f["hex"] for f in explained["fields"])) == frame
    assert explained["size"] == len(frame)


def test_ack_payload_is_text():
    assert by_name(ACK)["text (ASCII)"]["value"] == "SET_RATE LOW"


def test_corrupted_frame_is_rejected():
    corrupted = bytearray(TELEMETRY)
    corrupted[13] ^= 0xFF
    with pytest.raises(FrameError):
        explain_frame(bytes(corrupted))


def test_reader_keeps_only_the_last_valid_raw_frames():
    corrupted = bytearray(TELEMETRY)
    corrupted[13] ^= 0xFF
    reader = FrameReader()
    reader.feed(bytes(corrupted) + ACK)
    assert [r.data for r in reader.raw_log] == [ACK]
    reader.feed(TELEMETRY * (RAW_LOG_SIZE + 5))
    assert len(reader.raw_log) == RAW_LOG_SIZE
    assert reader.raw_log[-1].id == RAW_LOG_SIZE + 6


def test_api_returns_raw_frames_newest_first(monkeypatch):
    monkeypatch.setenv("GROUND_PORT", "sim")
    with TestClient(app) as client:
        client.post("/api/commands", json={"command": "PING"})
        client.post("/api/commands", json={"command": "SET_RATE HOLA"})
        frames = [f for f in client.get("/api/frames/raw").json() if f["type"] != "TELEMETRY"]
        assert [f["type"] for f in frames] == ["NAK", "ACK"]
        assert frames[0]["id"] > frames[1]["id"]
        assert abs(frames[0]["received_at"] - time.time()) < 10
        assert len(client.get("/api/frames/raw?limit=1").json()) == 1
        assert client.get("/api/frames/raw?limit=0").status_code == 422
