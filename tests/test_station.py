import time

from ground.frame import Ack, Nak
from ground.simulator import SimulatedSerial
from ground.station import GroundStation


def wait_until(condition, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


def make_station():
    station = GroundStation(SimulatedSerial(speed=50.0, timeout=0.1))
    station.start()
    return station


def test_receives_telemetry():
    station = make_station()
    try:
        assert wait_until(lambda: station.frames_received >= 2)
        assert station.latest is not None
        assert station.link_ok
        assert station.lost_frames == 0
    finally:
        station.stop()


def test_command_gets_ack():
    station = make_station()
    try:
        assert station.send_command("ping") == Ack("PING")
    finally:
        station.stop()


def test_command_gets_nak_with_reason():
    station = make_station()
    try:
        assert station.send_command("SET_RATE HOLA") == Nak("bad_value")
    finally:
        station.stop()


def test_lost_frames_are_counted_from_seq_gaps():
    station = GroundStation(SimulatedSerial())
    from ground.frame import Telemetry

    def tm(seq):
        return Telemetry(seq, 0, 0, 50.0, 0.0, 0, 0, 0, False)

    station._handle(tm(1))
    station._handle(tm(2))
    station._handle(tm(5))  # se perdieron la 3 y la 4
    assert station.lost_frames == 2
