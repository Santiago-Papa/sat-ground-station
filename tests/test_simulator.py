import pytest

from ground.frame import Ack, Nak, decode_frame
from ground.simulator import MODE_NOMINAL, MODE_SAFE, RATE_HIGH, RATE_LOW, SimulatedSatellite, SimulatedSerial
from ground.stream import FrameReader


def dark(t_s):
    return 100


def sunny(t_s):
    return 900


def test_first_telemetry_frame_is_valid():
    sat = SimulatedSatellite(battery=80.0, light_fn=dark)
    frames = FrameReader().feed(sat.advance(2000))  # MEDIUM: una trama cada 2 s
    assert len(frames) == 1
    assert frames[0].seq == 0
    assert frames[0].timestamp == 2
    assert frames[0].battery_pct == 76.0  # 2 s a oscuras: -2 %/s


def test_high_rate_drains_faster():
    sat = SimulatedSatellite(battery=80.0, light_fn=dark)
    sat.handle_command("SET_RATE HIGH")
    sat.advance(1000)
    assert sat.battery == 77.0  # -1 base -2 por transmitir una trama por segundo


def test_low_battery_enters_safe_mode_and_forces_low_rate():
    sat = SimulatedSatellite(battery=21.0, light_fn=dark)
    sat.advance(1000)
    assert sat.mode == MODE_SAFE
    assert sat.rate == RATE_LOW


def test_ping_is_acked():
    sat = SimulatedSatellite()
    assert decode_frame(sat.handle_command("PING")) == Ack("PING")


def test_unknown_command_is_naked():
    sat = SimulatedSatellite()
    assert decode_frame(sat.handle_command("HOLA")) == Nak("unknown_command")


def test_set_rate_bad_value():
    sat = SimulatedSatellite()
    assert decode_frame(sat.handle_command("SET_RATE HOLA")) == Nak("bad_value")


def test_cannot_raise_rate_in_safe_mode():
    sat = SimulatedSatellite()
    sat.handle_command("FORCE_SAFE")
    assert decode_frame(sat.handle_command("SET_RATE HIGH")) == Nak("safe_mode")
    assert sat.rate == RATE_LOW


def test_clear_safe_needs_battery_above_40():
    sat = SimulatedSatellite(battery=30.0, light_fn=sunny)
    sat.handle_command("FORCE_SAFE")
    assert decode_frame(sat.handle_command("CLEAR_SAFE")) == Nak("battery_low")
    sat.battery = 50.0
    assert decode_frame(sat.handle_command("CLEAR_SAFE")) == Ack("CLEAR_SAFE")
    assert sat.rate == RATE_LOW  # tras salir de SAFE se queda en LOW


def test_clear_safe_when_not_in_safe():
    sat = SimulatedSatellite()
    assert decode_frame(sat.handle_command("CLEAR_SAFE")) == Nak("not_in_safe")


def test_simulated_serial_speaks_the_same_protocol():
    link = SimulatedSerial(speed=100.0, timeout=0.5)  # 100x: 2 s simulados en 20 ms
    link.write(b"SET_RATE HIGH\n")
    reader = FrameReader()
    frames = []
    while len(frames) < 3:
        frames += reader.feed(link.read(64))
    assert frames[0] == Ack("SET_RATE HIGH")
    assert frames[1].rate == RATE_HIGH
    assert reader.errors == 0


def test_panel_opens_in_sun_and_stows_in_eclipse():
    sat = SimulatedSatellite(light_fn=dark)
    sat.advance(5000)
    assert sat.panel_angle == 10
    sat.light_fn = sunny
    sat.advance(5000)
    assert sat.panel_angle == 90


def test_manual_panel_angle_and_back_to_auto():
    sat = SimulatedSatellite(light_fn=sunny)
    assert decode_frame(sat.handle_command("SET_PANEL_ANGLE 45")) == Ack("SET_PANEL_ANGLE 45")
    frame = FrameReader().feed(sat.advance(4000))[-1]
    assert (frame.servo, frame.panel_auto) == (45, False)
    assert decode_frame(sat.handle_command("SET_PANEL AUTO")) == Ack("SET_PANEL AUTO")
    frame = FrameReader().feed(sat.advance(4000))[-1]
    assert (frame.servo, frame.panel_auto) == (90, True)


@pytest.mark.parametrize("value", ["", "HOLA", "9x", "-20", "9", "171"])
def test_panel_angle_bad_values(value):
    sat = SimulatedSatellite()
    assert decode_frame(sat.handle_command(f"SET_PANEL_ANGLE {value}")) == Nak("bad_value")
    assert sat.panel_auto


def test_stowed_panel_in_sun_ends_in_safe_mode_and_recovers():
    sat = SimulatedSatellite(battery=30.0, light_fn=sunny)
    sat.handle_command("SET_PANEL_ANGLE 10")
    sat.advance(20_000)
    assert sat.mode == MODE_SAFE  # plegado casi no carga: la batería cayó
    assert decode_frame(sat.handle_command("SET_PANEL_ANGLE 10")) == Nak("safe_mode")
    sat.advance(20_000)
    assert sat.panel_angle == 90  # SAFE devolvió el panel a AUTO
    assert sat.battery > 40


def test_high_temperature_enters_safe_mode_with_hysteresis():
    sat = SimulatedSatellite(light_fn=sunny)
    sat.temp = 50.0
    sat.advance(1000)
    assert sat.mode == MODE_SAFE
    assert decode_frame(sat.handle_command("CLEAR_SAFE")) == Nak("too_hot")
    sat.temp = 39.0
    assert decode_frame(sat.handle_command("CLEAR_SAFE")) == Ack("CLEAR_SAFE")
    assert sat.mode == MODE_NOMINAL


def test_timestamp_is_utc_only_with_rtc():
    with_rtc = FrameReader().feed(SimulatedSatellite(start_time=1_797_000_000).advance(2000))[0]
    assert (with_rtc.timestamp, with_rtc.rtc_ok) == (1_797_000_002, True)
    without_rtc = FrameReader().feed(SimulatedSatellite().advance(2000))[0]
    assert (without_rtc.timestamp, without_rtc.rtc_ok, without_rtc.temp_c) == (2, False, 0.0)
