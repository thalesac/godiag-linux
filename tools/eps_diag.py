#!/usr/bin/env python3
"""
Honda EPS Diagnostic Tool — Linux / GODIAG GD101

Replaces the panda-based scripts (01_check_eps_connection.py,
02_test_security_access.py) for use with the GODIAG GD101 J2534 adapter.

Usage:
    python3 tools/eps_diag.py check          # Check EPS connection
    python3 tools/eps_diag.py security       # Test security access
    python3 tools/eps_diag.py info           # Read all EPS info
    python3 tools/eps_diag.py scan           # Basic OBD-II scan
    python3 tools/eps_diag.py voltage        # Read adapter voltage

Options:
    --port /dev/ttyACM0    Serial port (default: /dev/ttyACM0)
"""

import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from honda.eps import HondaEPS, HONDA_UNIVERSAL_KEY, EPS_TX_ADDR
from honda.uds import UDSError


def cmd_check(args):
    """Check EPS connection."""
    print("=" * 60)
    print("Honda City 7G EPS Connection Check")
    print("=" * 60)
    print(f"EPS Address: 0x{EPS_TX_ADDR:08X}")
    print(f"Expected part: 39990-T14-B030")
    print(f"Port: {args.port}")
    print()

    eps = HondaEPS(args.port)

    print("Connecting to GODIAG GD101...")
    info = eps.connect()
    print(f"  Device: {info.get('version', 'unknown')}")
    print(f"  Voltage: {info.get('voltage', 'unknown')}")
    print()

    print("Checking EPS connection...")
    try:
        ok = eps.check_connection()
        if ok:
            print("  TesterPresent: OK")

            try:
                fw = eps.read_firmware_version()
                print(f"  Firmware: {fw}")
            except Exception as e:
                print(f"  Firmware read failed: {e}")

            print()
            print("=" * 60)
            print("SUCCESS: EPS is responding!")
            print("Next step: python3 tools/eps_diag.py security")
        else:
            print("  TesterPresent: FAILED")
            print()
            print("EPS not responding. Check:")
            print("  - Is the car in ON position (ignition on, engine OFF)?")
            print("  - Is the GODIAG plugged into the OBD-II port?")
    except Exception as e:
        print(f"  Error: {e}")
        print()
        print("EPS not responding. Check connections.")

    print("=" * 60)
    eps.close()


def cmd_security(args):
    """Test security access."""
    print("=" * 60)
    print("Honda City 7G EPS Security Access Test")
    print("=" * 60)
    print(f"Security Key: {HONDA_UNIVERSAL_KEY.hex()} (universal Honda Bosch)")
    print()

    eps = HondaEPS(args.port)
    info = eps.connect()
    print(f"Device: {info.get('version', 'unknown')}")
    print()

    try:
        print("[1/2] Entering extended diagnostic session...")
        result = eps.test_security_access()

        if result:
            print()
            print("=" * 60)
            print("SUCCESS! Security access GRANTED.")
            print("The universal Honda Bosch key works for this EPS.")
        else:
            print()
            print("=" * 60)
            print("FAILED: Universal key does NOT work.")
            print("This EPS uses a different security key.")
            print("See 02_test_security_access.py for details on finding it.")
    except Exception as e:
        print(f"Error: {e}")

    print("=" * 60)
    eps.close()


def cmd_info(args):
    """Read all available EPS information."""
    print("=" * 60)
    print("Honda EPS Information")
    print("=" * 60)

    eps = HondaEPS(args.port)
    info = eps.connect()
    print(f"Adapter: {info.get('version', 'unknown')}")
    print(f"Voltage: {info.get('voltage', 'unknown')}")
    print()

    readings = [
        ("Firmware Version", eps.read_firmware_version),
        ("Boot Version", eps.read_boot_version),
        ("Serial Number", eps.read_serial_number),
        ("HW Part Number", eps.read_hw_number),
    ]

    for name, func in readings:
        try:
            value = func()
            print(f"  {name}: {value}")
        except Exception as e:
            print(f"  {name}: ERROR ({e})")

    print()

    # DTCs
    try:
        dtc_data = eps.read_dtcs()
        print(f"  DTCs: {dtc_data.hex()}")
    except Exception as e:
        print(f"  DTCs: ERROR ({e})")

    print("=" * 60)
    eps.close()


def cmd_voltage(args):
    """Read adapter voltage."""
    from godiag.transport import GD101Transport
    from godiag.elm327 import ELM327

    transport = GD101Transport(args.port, baudrate=9600)
    transport.open()
    elm = ELM327(transport)
    info = elm.init()
    print(f"Device: {info.get('version', 'unknown')}")
    print(f"Voltage: {info.get('voltage', 'unknown')}")
    print(f"Description: {info.get('description', 'unknown')}")
    print(f"Device ID: {info.get('device_id', 'unknown')}")
    elm.close()


def cmd_scan(args):
    """Basic OBD-II scan."""
    from godiag.transport import GD101Transport
    from godiag.elm327 import ELM327

    print("=" * 60)
    print("OBD-II Scan via GODIAG GD101")
    print("=" * 60)

    transport = GD101Transport(args.port, baudrate=9600)
    transport.open()
    elm = ELM327(transport)
    info = elm.init()
    print(f"Device: {info.get('version', 'unknown')}")
    print(f"Voltage: {info.get('voltage', 'unknown')}")
    print()

    # Auto protocol
    elm.set_protocol(0)
    elm._send_ok("ATH0")  # Headers off for standard OBD
    elm.headers_on = False

    pids = [
        ("0100", "Supported PIDs 01-20"),
        ("010C", "Engine RPM"),
        ("010D", "Vehicle Speed"),
        ("0105", "Coolant Temperature"),
        ("0902", "VIN"),
    ]

    for pid, desc in pids:
        print(f"  [{pid}] {desc}")
        responses = elm.send_raw(pid, timeout=5.0)
        for resp in responses:
            print(f"    → {resp}")
        if not responses:
            print(f"    → (no response)")
        print()

    print("=" * 60)
    elm.close()


def main():
    parser = argparse.ArgumentParser(
        description="Honda EPS Diagnostic Tool (GODIAG GD101)")
    parser.add_argument("--port", default="/dev/ttyACM0", help="Serial port")

    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check", help="Check EPS connection")
    sub.add_parser("security", help="Test security access")
    sub.add_parser("info", help="Read all EPS info")
    sub.add_parser("scan", help="Basic OBD-II scan")
    sub.add_parser("voltage", help="Read adapter voltage")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    commands = {
        "check": cmd_check,
        "security": cmd_security,
        "info": cmd_info,
        "scan": cmd_scan,
        "voltage": cmd_voltage,
    }
    commands[args.command](args)


if __name__ == "__main__":
    main()
