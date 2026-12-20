import sys
import threading

import serial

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
        f"rate={RATES.get(frame.rate, frame.rate)}  sun={frame.in_sun}"
    )


def open_link(port: str):
    """'sim' abre el satélite simulado; cualquier otra cosa es un puerto serie real."""
    if port == "sim":
        return SimulatedSerial()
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
        print("Commands: PING, SET_RATE HIGH|MEDIUM|LOW, FORCE_SAFE, CLEAR_SAFE")
        while True:
            command = input().strip().upper()
            if command:
                ser.write((command + "\n").encode("ascii"))
                print(f">> {command}")


if __name__ == "__main__":
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
    try:
        main(port)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped")
