import time
from types import SimpleNamespace

import pytest
import serial

from ground import live
from ground.simulator import SimulatedSerial
from ground.station import GroundStation


def fake_ports(*ports):
    return lambda: [SimpleNamespace(device=d, vid=v, description="") for d, v in ports]


def test_finds_arduino_by_usb_id_whatever_the_port_name(monkeypatch):
    monkeypatch.setattr(live.list_ports, "comports", fake_ports(("/dev/ttyS0", None), ("/dev/ttyACM1", 0x2341)))
    assert live.find_board_port() == "/dev/ttyACM1"


def test_no_board_found(monkeypatch):
    monkeypatch.setattr(live.list_ports, "comports", fake_ports(("/dev/ttyS0", None)))
    with pytest.raises(serial.SerialException):
        live.find_board_port()


class UnpluggedLink:
    """Un enlace que falla al leer, como una placa que se desenchufó."""

    port = "/dev/ttyACM0"
    in_waiting = 0

    def read(self, size):
        raise serial.SerialException("device disconnected")

    def close(self):
        pass


def test_station_reconnects_after_unplug(monkeypatch):
    monkeypatch.setattr("ground.station.RECONNECT_S", 0.05)
    station = GroundStation(UnpluggedLink(), reopen=lambda: SimulatedSerial(speed=50.0, timeout=0.1))
    station.start()
    try:
        deadline = time.monotonic() + 3
        while station.frames_received == 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert station.reconnects == 1
        assert station.frames_received > 0
    finally:
        station.stop()
