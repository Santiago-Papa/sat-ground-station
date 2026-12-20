import time

from fastapi.testclient import TestClient

from ground.api import app


def wait_for_telemetry(client, timeout=8.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        r = client.get("/api/telemetry/latest")
        if r.status_code == 200:
            return r.json()
        time.sleep(0.1)
    raise AssertionError("no telemetry")


def test_status_and_latest_telemetry(monkeypatch):
    monkeypatch.setenv("GROUND_PORT", "sim")
    with TestClient(app) as client:
        latest = wait_for_telemetry(client)
        assert latest["seq"] == 0
        assert 0 <= latest["battery_pct"] <= 100
        status = client.get("/api/status").json()
        assert status["link_ok"] is True
        assert status["crc_errors"] == 0


def test_command_ack_and_nak(monkeypatch):
    monkeypatch.setenv("GROUND_PORT", "sim")
    with TestClient(app) as client:
        assert client.post("/api/commands", json={"command": "PING"}).json() == {"result": "ACK", "command": "PING"}
        r = client.post("/api/commands", json={"command": "SET_RATE HOLA"})
        assert r.json() == {"result": "NAK", "reason": "bad_value"}


def test_websocket_pushes_telemetry(monkeypatch):
    monkeypatch.setenv("GROUND_PORT", "sim")
    with TestClient(app) as client:
        with client.websocket_connect("/ws/telemetry") as ws:
            data = ws.receive_json()
            assert "battery_pct" in data


def test_panel_is_served(monkeypatch):
    monkeypatch.setenv("GROUND_PORT", "sim")
    with TestClient(app) as client:
        r = client.get("/")
        assert r.status_code == 200
        assert "Ground Station" in r.text


def test_switch_source(monkeypatch):
    monkeypatch.setenv("GROUND_PORT", "sim")
    with TestClient(app) as client:
        r = client.post("/api/source", json={"source": "/dev/does-not-exist"})
        assert r.status_code == 400
        assert client.get("/api/status").json()["source"] == "sim"  # la anterior sigue andando
        assert client.post("/api/source", json={"source": "sim"}).status_code == 200
