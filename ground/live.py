import sys
import serial

from ground.stream import FrameReader

MODES = {0: "NOMINAL", 1: "SAFE"}
RATES = {0: "HIGH", 1: "MEDIUM", 2: "LOW"}


def main(port: str) -> None:
    reader = FrameReader()
    with serial.Serial(port, 115200, timeout=1) as ser:
        print(f"Listening on {port} (Ctrl+C to stop)")
        while True:
            data = ser.read(ser.in_waiting or 1)
            for t in reader.feed(data):
                print(
                    f"seq={t.seq:5d}  t={t.timestamp:5d}s  light={t.light:4d}  "
                    f"bat={t.battery_pct:5.1f}%  mode={MODES.get(t.mode, t.mode)}  "
                    f"rate={RATES.get(t.rate, t.rate)}  sun={t.in_sun}  errors={reader.errors}"
                )


if __name__ == "__main__":
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
    try:
        main(port)
    except KeyboardInterrupt:
        print("\nStopped")