"""Tests for CRC-16/MODBUS and frame logic (no hardware needed)."""

import struct
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from godiag.transport import crc16_modbus


def test_crc16_modbus_empty():
    assert crc16_modbus(b"") == 0xFFFF  # init value with no data


def test_crc16_modbus_known_vectors():
    # Standard MODBUS CRC test vector: "123456789" → 0x4B37
    assert crc16_modbus(b"123456789") == 0x4B37


def test_crc16_modbus_single_byte():
    assert isinstance(crc16_modbus(b"\x00"), int)
    assert isinstance(crc16_modbus(b"\x01"), int)


def test_crc16_modbus_zeros():
    # 16 zero bytes with init=0xFFFF
    result = crc16_modbus(bytes(16))
    assert isinstance(result, int)


def test_crc16_modbus_ff():
    result = crc16_modbus(b"\xff")
    assert isinstance(result, int)
    assert 0 <= result <= 0xFFFF


def test_honda_seed_key():
    """Test the Honda Bosch seed-key algorithm."""
    from honda.eps import calculate_session_key, HONDA_UNIVERSAL_KEY

    # Known test: seed=0x0000 with universal key
    key = calculate_session_key(HONDA_UNIVERSAL_KEY, b"\x00\x00")
    assert len(key) == 2
    assert isinstance(key, bytes)

    # Seed=0x1234
    key2 = calculate_session_key(HONDA_UNIVERSAL_KEY, b"\x12\x34")
    assert len(key2) == 2
    # Different seed should give different key
    assert key != key2


def test_uds_error_codes():
    """Test UDS error code mapping."""
    from honda.uds import UDSError

    err = UDSError(0x27, 0x35)
    assert "invalidKey" in str(err)
    assert "0x27" in str(err)

    err2 = UDSError(0x10, 0x78)
    assert "requestCorrectlyReceivedResponsePending" in str(err2)


def test_constants():
    """Test J2534 constants are defined."""
    from godiag.constants import (
        USB_VID, USB_PID, ISO15765, CAN,
        PASS_FILTER, FLOW_CONTROL_FILTER,
        STATUS_NOERROR, ERR_DEVICE_NOT_CONNECTED,
        CRC16_POLY,
    )
    assert USB_VID == 0xE327
    assert USB_PID == 0x2534
    assert ISO15765 == 6
    assert CAN == 5
    assert CRC16_POLY == 0xA001


if __name__ == "__main__":
    tests = [v for k, v in globals().items() if k.startswith("test_")]
    passed = 0
    failed = 0
    for test in tests:
        try:
            test()
            print(f"  PASS: {test.__name__}")
            passed += 1
        except Exception as e:
            print(f"  FAIL: {test.__name__}: {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
