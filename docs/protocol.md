# Satellite ↔ Ground Station Protocol

**Document version:** 1.0 (2026-12-20)
**Wire protocol version (`VER` byte):** 1

This document is the contract between the satellite firmware (`firmware/sat_firmware`)
and the ground station (`ground/`). Both sides are implemented against this document,
not against each other's code.

## 1. Physical link

| Parameter | Value |
|---|---|
| Interface | UART over USB (Arduino Mega 2560) |
| Baud rate | 115200 |
| Format | 8N1 (8 data bits, no parity, 1 stop bit) |

Note: opening the serial port resets the Arduino.

## 2. Frame format

```
+------+------+-----+------+-----+-------------------+--------+
| 0xAA | 0x55 | VER | TYPE | LEN | PAYLOAD (LEN B)   | CRC16  |
+------+------+-----+------+-----+-------------------+--------+
   1      1      1     1      1        LEN               2
```

| Field | Size | Description |
|---|---|---|
| SYNC | 2 B | Always `0xAA 0x55`. Marks the start of a frame. |
| VER | 1 B | Wire protocol version. Currently `1`. |
| TYPE | 1 B | Frame type (see section 4). |
| LEN | 1 B | Number of payload bytes (0–255). |
| PAYLOAD | LEN B | Depends on TYPE. |
| CRC16 | 2 B | Checksum over `VER`, `TYPE`, `LEN` and `PAYLOAD` (SYNC excluded). |

### Byte order

All multi-byte fields, including the CRC, are **little-endian** (least significant byte first).
Example: `725 = 0x02D5` is sent as `D5 02`. In Python: `struct.unpack('<...')`.

### CRC

**CRC-16/CCITT-FALSE**

| Parameter | Value |
|---|---|
| Polynomial | `0x1021` |
| Initial value | `0xFFFF` |
| Reflect input / output | No / No |
| Final XOR | `0x0000` |
| Check value (`"123456789"`) | `0x29B1` |

A frame whose CRC does not match is **discarded** by the receiver.

## 3. Receiver behaviour

1. Search the byte stream for `0xAA 0x55`.
2. Read `VER`, `TYPE`, `LEN`, then `LEN` payload bytes and 2 CRC bytes.
3. Recompute the CRC. If it does not match, drop the frame and search for the next SYNC.
4. Unknown `VER` or `TYPE`: drop the frame and count it as an error.

## 4. Frame types

| TYPE | Name | Direction | Status |
|---|---|---|---|
| `0x01` | TELEMETRY | satellite → ground | Defined (v1.0) |
| `0x10` | COMMAND | ground → satellite | To be defined |
| `0x11` | ACK | satellite → ground | To be defined |
| `0x12` | NAK | satellite → ground | To be defined |

Until binary commands are defined, commands are sent as text lines
(`PING`, `SET_RATE HIGH|MEDIUM|LOW`, `FORCE_SAFE`, `CLEAR_SAFE`), terminated by `\n`.

## 5. TELEMETRY payload (TYPE `0x01`, LEN = 16)

| Offset | Field | Type | Unit / scale | Notes |
|---|---|---|---|---|
| 0 | seq | uint16 | counter | Increments every frame, wraps 65535 → 0. Gaps mean lost frames. |
| 2 | timestamp | uint32 | seconds | Uptime for now. Will be RTC time (DS3231). |
| 6 | light | uint16 | raw ADC 0–1023 | LDR reading. |
| 8 | battery | uint16 | 0.1 % | `725` = 72.5 %. Range 0–1000. |
| 10 | temp | int16 | 0.1 °C | From DS3231. `0` until the RTC is connected. |
| 12 | mode | uint8 | enum | `0` NOMINAL, `1` SAFE. |
| 13 | rate | uint8 | enum | `0` HIGH (1 s), `1` MEDIUM (2 s), `2` LOW (5 s). |
| 14 | servo | uint8 | degrees 0–180 | Solar panel angle. `0` until the servo is connected. |
| 15 | flags | uint8 | bit field | bit 0 = in sun. Bits 1–7 reserved (0). |

Total frame size: 2 + 3 + 16 + 2 = **23 bytes**.

### Example

seq=1, timestamp=42 s, light=850, battery=72.5 %, temp=0, NOMINAL, HIGH, servo=0, in sun:

```
AA 55 01 01 10 01 00 2A 00 00 00 52 03 D5 02 00 00 00 00 00 01 D7 B0
```

| Bytes | Meaning |
|---|---|
| `AA 55` | SYNC |
| `01` | VER = 1 |
| `01` | TYPE = TELEMETRY |
| `10` | LEN = 16 |
| `01 00` | seq = 1 |
| `2A 00 00 00` | timestamp = 42 |
| `52 03` | light = 850 |
| `D5 02` | battery = 725 → 72.5 % |
| `00 00` | temp = 0 |
| `00` | mode = NOMINAL |
| `00` | rate = HIGH |
| `00` | servo = 0 |
| `01` | flags: in sun |
| `D7 B0` | CRC16 = `0xB0D7` |

## 6. Versioning policy

- **Document version** (`1.0`, `1.1`, …): any change to this document.
- **Wire version** (`VER` byte): changes only when the bytes on the wire change.
  - Fix or clarification in the text, no byte changes: `1.0 → 1.1`, `VER` stays `1`.
  - New or changed field: `→ 2.0`, `VER = 2`. The ground station must keep accepting `VER = 1`.
- History is kept by Git; there is a single `protocol.md` (no copies per version).

## Changelog

| Version | Date | Change |
|---|---|---|
| 1.0 | 2026-12-20 | Initial version: frame format, CRC, TELEMETRY payload. |
