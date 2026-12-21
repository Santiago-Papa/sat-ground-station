import sys
import threading

import serial
from serial.tools import list_ports

from ground.frame import Ack, Nak, Telemetry
from ground.simulator import SimulatedSerial
from ground.stream import FrameReader

MODES = {0: "NOMINAL", 1: "SAFE"}
RATES = {0: "HIGH", 1: "MEDIUM", 2: "LOW"}


def format_frame(frame: Telemetry | Ack | Nak) -> str:
    if isinstance(frame, Ack):
        return f"<< ACK {frame.command}"
    if isinstance(frame, Nak):
        return f"<< NAK {frame.reason}"
    return (
        f"seq={frame.seq:5d}  t={frame.timestamp:5d}s  light={frame.light:4d}  "
        f"bat={frame.battery_pct:5.1f}%  mode={MODES.get(frame.mode, frame.mode)}  "
        f"rate={RATES.get(frame.rate, frame.rate)}  sun={frame.in_sun}  "
        f"temp={frame.temp_c:.1f}C  panel={frame.servo} {'AUTO' if frame.panel_auto else 'MANUAL'}"
    )


# Fabricantes de placas Arduino (VID USB): Arduino LLC, Arduino SRL y el chip CH340 de los clones
ARDUINO_VIDS = {0x2341, 0x2A03, 0x1A86}


def find_board_port() -> str:
    """Busca la placa por su identificador USB (VID), no por el nombre del puerto.

    El nombre cambia según la máquina (COM7, /dev/ttyACM0, /dev/ttyACM1, /dev/cu.usbmodem...),
    pero el VID del fabricante es siempre el mismo.
    """
    for port in list_ports.comports():
        if port.vid in ARDUINO_VIDS:
            return port.device
    raise serial.SerialException("no Arduino board found on any serial port")


def open_link(port: str):
    """'sim': satélite simulado. 'auto': busca la placa sola. Otra cosa: ese puerto serie."""
    if port == "sim":
        return SimulatedSerial()
    if port == "auto":
        port = find_board_port()
    return serial.Serial(port, 115200, timeout=1)


def receive_loop(ser, reader: FrameReader) -> None:
    """Corre en un hilo aparte: lee el puerto y muestra cada trama que llega."""
    while ser.is_open:
        try:
            data = ser.read(ser.in_waiting or 1)
        except Exception:
            break  # el puerto se cerró (por ejemplo, al salir con Ctrl+C)
        for frame in reader.feed(data):
            print(format_frame(frame))


def main(port: str) -> None:
    reader = FrameReader()
    with open_link(port) as ser:
        threading.Thread(target=receive_loop, args=(ser, reader), daemon=True).start()
        print(f"Listening on {port}. Type a command and press Enter (Ctrl+C to stop).")
        print("Commands: PING, SET_RATE HIGH|MEDIUM|LOW, FORCE_SAFE, CLEAR_SAFE, SET_PANEL AUTO, SET_PANEL_ANGLE 10-170")
        while True:
            command = input().strip().upper()
            if command:
                ser.write((command + "\n").encode("ascii"))
                print(f">> {command}")


if __name__ == "__main__":
    port = sys.argv[1] if len(sys.argv) > 1 else "auto"
    try:
        main(port)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped")
