# sat-ground-station

[![CI](https://github.com/Santiago-Papa/sat-ground-station/actions/workflows/ci.yml/badge.svg)](https://github.com/Santiago-Papa/sat-ground-station/actions/workflows/ci.yml)

A miniature satellite built on an Arduino Mega, and the Python ground station that receives its telemetry and sends it commands. The two talk over a serial link using a small binary protocol designed for this project.

No hardware is needed to try it: the ground station includes a simulated satellite that speaks the same protocol.

![Web panel showing a decoded telemetry frame](docs/images/panel.png)

<!-- VIDEO: replace this line with  [Watch the demo (2 min)](URL)  -->

## Quick start

You only need Docker and Git:

```bash
git clone https://github.com/Santiago-Papa/sat-ground-station.git
cd sat-ground-station
docker build -t sat-ground-station .
docker run --rm -p 8000:8000 sat-ground-station
```

Open <http://localhost:8000> for the panel, or <http://localhost:8000/docs> for the interactive API documentation.

Things to try in the panel:

1. Open **Raw frames** to see each frame in hex, split into its fields.
2. Send `FORCE_SAFE`, then `SET_RATE HIGH`. The satellite rejects the second command with `NAK safe_mode`.
3. Send `CLEAR_SAFE` to return to normal operation. It is accepted only if the battery is above 40 %.

## How it works

```mermaid
flowchart LR
    subgraph sat[Satellite]
        FW[Arduino firmware<br/>sensors, battery model, modes]
        SIM[Python simulator<br/>same rules, no hardware]
    end
    subgraph ground[Ground station, Python]
        FR[FrameReader<br/>sync, CRC, decoding]
        GS[GroundStation<br/>state, history, commands]
        API[FastAPI<br/>REST and WebSocket]
    end
    WEB[Web panel<br/>PC or phone]

    FW -- UART over USB --> FR
    SIM -. in memory .-> FR
    FR --> GS --> API --> WEB
    WEB -- commands --> API
    GS -- text commands --> sat
```

**Satellite.** The firmware reads a light sensor and a real-time clock with a temperature sensor, moves a servo that acts as the solar panel, and models a battery. The battery charges in the light and drains with every transmission, so reporting more often costs energy.

**Ground station.** A background thread reads bytes from the link, rebuilds valid frames and updates the latest state. The API exposes that state and forwards commands, waiting for the satellite to accept or reject each one.

## The link

Everything the satellite sends is a binary frame:

```
+------+------+-----+------+-----+-------------------+--------+
| 0xAA | 0x55 | VER | TYPE | LEN | PAYLOAD (LEN B)   | CRC16  |
+------+------+-----+------+-----+-------------------+--------+
```

- **Framing:** a serial port delivers a stream of bytes, not messages. The receiver looks for `AA 55`, uses `LEN` to find the end of the frame, and checks the CRC.
- **Corruption:** a frame with a bad CRC is dropped and counted. The receiver then moves forward one byte and searches for the next frame.
- **Loss:** each telemetry frame has a sequence number, so a gap reveals how many frames were lost.
- **Loss of signal:** the link is reported as down after 10 seconds without a valid frame.
- **Size:** a full telemetry report takes 23 bytes.

Every command gets one reply: an `ACK` that repeats the command, or a `NAK` with the reason.

| Command | Effect | Can be rejected with |
|---|---|---|
| `PING` | Checks that the satellite answers | |
| `SET_RATE HIGH\|MEDIUM\|LOW` | Reports every 1, 2 or 5 s | `bad_value`, `safe_mode` |
| `SET_PANEL_ANGLE <10-170>` | Moves the solar panel to a fixed angle | `bad_value`, `safe_mode` |
| `SET_PANEL AUTO` | Lets the satellite control the panel | |
| `FORCE_SAFE` | Enters SAFE mode | |
| `CLEAR_SAFE` | Leaves SAFE mode | `not_in_safe`, `battery_low`, `too_hot` |

The full specification, with byte offsets and example frames, is in [docs/protocol.md](docs/protocol.md).

### SAFE mode

The satellite enters SAFE mode by itself when the battery falls below 20 % or the temperature reaches 45 °C. It then reports at the lowest rate, takes back control of the solar panel, and rejects commands that would work against its recovery.

It leaves SAFE mode only on command, and only with the battery above 40 % and the temperature below 40 °C. The gap between the entry and exit limits stops it from switching back and forth around a single value.

## Design decisions

- **The simulator replaces the serial port, not the ground station.** It offers the same methods as a `pyserial` port, so the parser, the API and the panel run the same code with or without the board. This is what lets CI test the whole path without hardware.
- **The firmware never blocks.** It uses `millis()` instead of `delay()`, so it can keep reading commands while the servo moves and telemetry goes out.
- **Replies are binary frames too.** In the first version the firmware answered in plain text, and the frame reader discarded those answers as noise. Version 1.1 of the protocol put every reply in a frame.
- **The board is found by its USB vendor ID.** Port names change between machines and USB sockets. If the board is unplugged, the station keeps retrying and reconnects when it returns.

## Running with the board

| Part | Arduino Mega pin |
|---|---|
| Light sensor (LDR to 5 V, 10 kΩ to GND) | A0 |
| DS3231 clock and temperature (I2C, 3.3 V) | SDA 20, SCL 21 |
| Solar panel servo | 9 |
| Report LEDs: red, yellow, green | 5, 6, 7 |

1. Upload `firmware/sat_firmware` from the Arduino IDE. It needs the `RTClib` and `Adafruit BusIO` libraries.
2. Set up Python (developed and tested with 3.14):

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt
   ```

3. Start the station:

   ```bash
   # Linux: finds the board by itself
   GROUND_PORT=auto uvicorn ground.api:app

   # Windows with WSL2: also passes the USB device to WSL (needs usbipd-win)
   bash scripts/run_board.sh
   ```

`run_board.sh` listens on the local network, so a phone on the same Wi-Fi can open the panel at `http://<PC address>:8000` if the firewall allows it.

`GROUND_PORT` can be `sim` (the default), `auto`, or a port such as `/dev/ttyACM0`. The panel can also switch between them while running.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/status` | Link state, received and lost frames, errors |
| GET | `/api/telemetry/latest` | Last telemetry report |
| GET | `/api/telemetry/history` | Recent reports |
| GET | `/api/frames/raw` | Recent frames in hex, explained field by field |
| GET | `/api/ports` | Serial ports on this machine |
| POST | `/api/commands` | Sends a command and returns its ACK or NAK |
| POST | `/api/source` | Switches between simulator and board |
| WebSocket | `/ws/telemetry` | Telemetry as it arrives |

```bash
curl -X POST http://localhost:8000/api/commands \
  -H "Content-Type: application/json" \
  -d '{"command": "SET_RATE HIGH"}'
# {"result":"ACK","command":"SET_RATE HIGH"}
```

## Tests and CI

With the Python environment above:

```bash
pytest
```

The tests cover corrupted, truncated and split frames, lost frames, SAFE mode rules, reconnection and the API. None of them need the board.

On every push to `main` and every pull request, GitHub Actions runs the tests, builds the Docker image, starts it and checks that the API responds.

## Limitations and next steps

- **The link is a USB cable, not a radio.** There is no modulation, Doppler shift, noise or limited contact time. Simulating contact windows would be the next step.
- **Commands travel as plain text without a CRC.** Only the satellite-to-ground direction is protected. The protocol already reserves a frame type for binary commands.
- **The API has no authentication**, so it should only be used on a trusted network. The CRC detects errors, but it does not provide security.
- **Telemetry is kept in memory** (the last 300 reports) and is lost on restart.
- **The battery is a model**, not a measurement. The light, temperature, time and panel angle come from the hardware when the board is connected.

## Project layout

```
firmware/     Arduino code (C++)
ground/       Ground station: protocol, simulator, API and web panel
tests/        pytest suite
docs/         Protocol specification
scripts/      Helper to run with the board from WSL2
```

Code comments are in Spanish.

## Author

**Santiago Papa** · [GitHub](https://github.com/Santiago-Papa)
