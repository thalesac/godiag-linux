# GODIAG GD101 Protocol Notes

## Hardware

| Property | Value |
|----------|-------|
| USB VID:PID | `e327:2534` (NATIONS Semiconductor) |
| MCU | Nations N32G43x (ARM Cortex-M4F, 108 MHz) |
| USB Class | CDC ACM (virtual serial port) |
| Linux device | `/dev/ttyACM0` via `cdc_acm` driver |
| Default baud | 9600 bps, 8N1 |
| Firmware | ELM327 v1.3a compatible |

## Protocol

The GD101 uses the standard **ELM327 AT command set** at 9600 baud over USB CDC ACM.

### Key AT Commands

| Command | Description |
|---------|-------------|
| `ATZ` | Reset |
| `ATE0` | Echo off |
| `ATH1` | Headers on |
| `ATS1` | Spaces on |
| `ATSP X` | Set protocol (0=auto, 6=CAN 11bit 500k, 7=CAN 29bit 500k) |
| `ATSH XXX` | Set CAN header (transmit ID) |
| `ATCP XX` | Set CAN priority byte (for 29-bit IDs) |
| `ATCF XXXXXXXX` | Set CAN receive filter |
| `ATCM XXXXXXXX` | Set CAN receive mask |
| `ATCFC1` | Enable CAN flow control (ISO-TP) |
| `ATAL` | Allow long messages |
| `ATST XX` | Set response timeout (units of 4ms) |
| `ATRV` | Read voltage |

### CAN/UDS Communication

ISO-TP multi-frame messages are handled by ELM327's built-in flow control.
UDS payloads are sent as hex strings; ELM327 wraps them in ISO-TP frames automatically.

### Supported Protocols

| ID | Protocol |
|----|----------|
| 0 | Auto |
| 1 | SAE J1850 PWM |
| 2 | SAE J1850 VPW |
| 3 | ISO 9141-2 |
| 4 | ISO 14230-4 KWP (5 baud init) |
| 5 | ISO 14230-4 KWP (fast init) |
| 6 | ISO 15765-4 CAN (11-bit, 500 kbps) |
| 7 | ISO 15765-4 CAN (29-bit, 500 kbps) |
| 8 | ISO 15765-4 CAN (11-bit, 250 kbps) |
| 9 | ISO 15765-4 CAN (29-bit, 250 kbps) |
