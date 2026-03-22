"""
Honda EPS (Electric Power Steering) diagnostic module.

Implements Honda Bosch EPS communication via UDS over CAN (ISO 15765).
"""

import struct

from godiag.elm327 import ELM327
from godiag.transport import GD101Transport
from honda.uds import UdsClient, SessionType, AccessType, UDSError


# Honda EPS physical address (29-bit CAN ID)
EPS_TX_ADDR = 0x18DA30F1
EPS_RX_ADDR = 0x18DAF130

# Honda universal Bosch EPS security key constants
HONDA_UNIVERSAL_KEY = b'\x01\x11\x01\x12\x11\x20'

# Common DIDs
DID_APPLICATION_SOFTWARE_ID = 0xF181
DID_BOOT_SOFTWARE_ID = 0xF180
DID_ECU_SERIAL_NUMBER = 0xF18C
DID_SYSTEM_SUPPLIER_ECU_HW_NUMBER = 0xF192
DID_VIN = 0xF190


def calculate_session_key(const_bytes: bytes, seed_bytes: bytes) -> bytes:
    """Honda Bosch seed-key algorithm.

    Ported from scripts/02_test_security_access.py
    """
    k0, k1, k2 = struct.unpack('!HHH', const_bytes)
    seed = struct.unpack('!H', seed_bytes)[0]
    if k2 == 0:
        k2 = 0x10000
    key = (seed + k0) ^ (seed * k1) % k2
    return struct.pack('!H', key)


class HondaEPS:
    """Honda EPS diagnostic interface via GODIAG GD101."""

    def __init__(self, port: str = "/dev/ttyACM0"):
        self.port = port
        self.transport = None
        self.elm = None
        self.uds = None

    def connect(self) -> dict:
        """Connect to the GODIAG device and configure for Honda EPS."""
        # Open serial transport
        self.transport = GD101Transport(self.port, baudrate=9600)
        self.transport.open(timeout=2.0)

        # Initialize ELM327
        self.elm = ELM327(self.transport)
        info = self.elm.init()

        # Create UDS client for Honda EPS
        self.uds = UdsClient(self.elm, EPS_TX_ADDR, EPS_RX_ADDR)
        self.uds.setup()

        return info

    def close(self):
        """Disconnect."""
        if self.elm:
            self.elm.close()

    def check_connection(self) -> bool:
        """Check if EPS responds to TesterPresent."""
        try:
            self.uds.tester_present()
            return True
        except Exception:
            return False

    def read_firmware_version(self) -> str:
        """Read the EPS firmware version."""
        data = self.uds.read_data_by_identifier(DID_APPLICATION_SOFTWARE_ID)
        return data.decode("ascii", errors="replace")

    def read_boot_version(self) -> str:
        """Read boot software version."""
        data = self.uds.read_data_by_identifier(DID_BOOT_SOFTWARE_ID)
        return data.decode("ascii", errors="replace")

    def read_serial_number(self) -> str:
        """Read ECU serial number."""
        data = self.uds.read_data_by_identifier(DID_ECU_SERIAL_NUMBER)
        return data.decode("ascii", errors="replace")

    def read_hw_number(self) -> str:
        """Read hardware part number."""
        data = self.uds.read_data_by_identifier(DID_SYSTEM_SUPPLIER_ECU_HW_NUMBER)
        return data.decode("ascii", errors="replace")

    def read_dtcs(self) -> bytes:
        """Read stored diagnostic trouble codes."""
        return self.uds.read_dtc_info(0x01)

    def clear_dtcs(self) -> None:
        """Clear all stored DTCs."""
        self.uds.clear_dtc()

    def test_security_access(self, key_bytes: bytes = HONDA_UNIVERSAL_KEY) -> bool:
        """Test UDS SecurityAccess with the Honda universal key.

        Returns True if access was granted.
        """
        # Enter extended diagnostic session
        self.uds.diagnostic_session_control(SessionType.EXTENDED_DIAGNOSTIC)

        # Request seed
        seed_resp = self.uds.security_access(AccessType.REQUEST_SEED)
        seed = seed_resp[-2:]  # Last 2 bytes are the seed

        # Calculate key
        key = calculate_session_key(key_bytes, seed)

        # Send key
        try:
            self.uds.security_access(AccessType.SEND_KEY, key)
            return True
        except UDSError as e:
            if e.nrc == 0x35:  # invalidKey
                return False
            raise
