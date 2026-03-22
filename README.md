# godiag-linux

Open-source Linux driver and diagnostic tool for the **GODIAG GD101 J2534 Nano** OBD-II adapter.

No manufacturer Linux driver exists — this project fills that gap.

## What is the GODIAG GD101?

The GD101 is a USB OBD-II diagnostic adapter sold as a "J2534 PassThru" device. It uses a **Nations N32G43x** ARM Cortex-M4 microcontroller and presents as a standard USB CDC ACM serial device on Linux — no custom kernel driver needed.

The device implements the **ELM327 v1.3a** command set at 9600 baud and supports all standard automotive protocols: CAN, ISO 15765 (ISO-TP), ISO 9141, ISO 14230 (KWP2000), and J1850.

## Hardware

| Property | Value |
|----------|-------|
| USB VID:PID | `e327:2534` |
| MCU | Nations N32G43x (ARM Cortex-M4F) |
| USB Class | CDC ACM |
| Linux device | `/dev/ttyACM0` |
| Kernel driver | `cdc_acm` (built-in) |
| Baud rate | 9600 |
| Firmware | ELM327 v1.3a compatible |

Also compatible with the **VNCI J2534 Nano** (same hardware, different branding).

## Install

```bash
git clone <repo-url>
cd godiag-linux
pip install pyserial
```

### Permissions

The device appears as `/dev/ttyACM0`. To access it without root:

```bash
# Option A: Add yourself to the dialout group (permanent, requires re-login)
sudo usermod -aG dialout $USER

# Option B: Quick fix (resets on replug)
sudo chmod 666 /dev/ttyACM0
```

## Usage

### Quick test

```bash
python3 tools/eps_diag.py voltage
```

```
Device: ELM327 v1.3a
Voltage: 12.4V
Description: OBDII to RS232 Interpreter
```

### OBD-II scan

```bash
python3 tools/eps_diag.py scan
```

### Honda EPS diagnostics

Requires the GD101 plugged into a Honda vehicle's OBD-II port with ignition ON:

```bash
# Check EPS connection (TesterPresent, read firmware version)
python3 tools/eps_diag.py check

# Test UDS SecurityAccess
python3 tools/eps_diag.py security

# Read all available EPS information
python3 tools/eps_diag.py info
```

### As a library

```python
from godiag.transport import GD101Transport
from godiag.elm327 import ELM327
from honda.uds import UdsClient
from honda.eps import HondaEPS

# Quick: Honda EPS diagnostics
eps = HondaEPS("/dev/ttyACM0")
eps.connect()
print(eps.read_firmware_version())
print(eps.test_security_access())
eps.close()

# Low-level: Direct ELM327 access
transport = GD101Transport("/dev/ttyACM0", baudrate=9600)
transport.open()
elm = ELM327(transport)
elm.init()
elm.set_can_29bit_500k()
elm.set_header(0x18DA30F1, extended=True)
responses = elm.send_raw("3E 00")  # UDS TesterPresent
elm.close()

# Mid-level: UDS client for any ECU
transport = GD101Transport("/dev/ttyACM0", baudrate=9600)
transport.open()
elm = ELM327(transport)
elm.init()
client = UdsClient(elm, tx_addr=0x7E0, rx_addr=0x7E8)
client.setup()
client.tester_present()
dtcs = client.read_dtc_info()
client.close()
```

## Project Structure

```
godiag-linux/
├── godiag/                  # Core driver
│   ├── transport.py         # Serial transport, CRC-16/MODBUS
│   ├── elm327.py            # ELM327 AT command interface
│   └── constants.py         # USB IDs, J2534 protocol constants
├── honda/                   # Honda-specific modules
│   ├── uds.py               # UDS client (ISO 14229)
│   └── eps.py               # Honda EPS (addresses, seed-key)
├── tools/
│   └── eps_diag.py          # CLI diagnostic tool
├── tests/
│   └── test_transport.py    # Unit tests (no hardware needed)
├── docs/
│   └── protocol_spec.md     # Protocol notes
└── requirements.txt
```

## Limitations

- **ELM327 throughput** — ~50-100 CAN frames/sec (adequate for diagnostics, slow for firmware dump/flash)
- **ISO-TP multi-frame** — Basic flow control; very large transfers may need retry logic
- **Single channel** — One active protocol at a time
- **Honda EPS focus** — The `honda/` module targets Honda Bosch EPS; the `godiag/` core is generic and works with any vehicle

For heavy operations like firmware dumping, consider using a comma.ai panda or Tactrix OpenPort with native CAN support.

## License

MIT

## Acknowledgments

- [python-OBD](https://github.com/brendan-w/python-OBD) — ELM327 reference
- [OpenJ2534](https://github.com/jakka351/OpenJ2534) — J2534 resources
- [openpilot](https://github.com/commaai/openpilot) — Honda UDS reference
