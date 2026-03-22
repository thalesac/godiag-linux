"""
UDS (Unified Diagnostic Services) client over ELM327.

Implements ISO 14229 diagnostic services using the ELM327 AT command interface.
"""

import struct
import time
from typing import Optional
from enum import IntEnum

from godiag.elm327 import ELM327


class UDSError(Exception):
    """UDS negative response."""
    NRC_CODES = {
        0x10: "generalReject",
        0x11: "serviceNotSupported",
        0x12: "subFunctionNotSupported",
        0x13: "incorrectMessageLengthOrInvalidFormat",
        0x14: "responseTooLong",
        0x21: "busyRepeatRequest",
        0x22: "conditionsNotCorrect",
        0x24: "requestSequenceError",
        0x25: "noResponseFromSubnetComponent",
        0x26: "failurePreventsExecutionOfRequestedAction",
        0x31: "requestOutOfRange",
        0x33: "securityAccessDenied",
        0x35: "invalidKey",
        0x36: "exceededNumberOfAttempts",
        0x37: "requiredTimeDelayNotExpired",
        0x70: "uploadDownloadNotAccepted",
        0x71: "transferDataSuspended",
        0x72: "generalProgrammingFailure",
        0x73: "wrongBlockSequenceCounter",
        0x78: "requestCorrectlyReceivedResponsePending",
        0x7E: "subFunctionNotSupportedInActiveSession",
        0x7F: "serviceNotSupportedInActiveSession",
    }

    def __init__(self, service_id: int, nrc: int):
        self.service_id = service_id
        self.nrc = nrc
        name = self.NRC_CODES.get(nrc, f"unknown_0x{nrc:02X}")
        super().__init__(f"UDS NRC 0x{nrc:02X} ({name}) for service 0x{service_id:02X}")


class SessionType(IntEnum):
    DEFAULT = 0x01
    PROGRAMMING = 0x02
    EXTENDED_DIAGNOSTIC = 0x03


class AccessType(IntEnum):
    REQUEST_SEED = 0x01
    SEND_KEY = 0x02


class UdsClient:
    """UDS client using ELM327 transport.

    Drop-in replacement for panda's UdsClient for use with GODIAG GD101.
    """

    def __init__(self, elm: ELM327, tx_addr: int, rx_addr: int = 0,
                 timeout: float = 5.0):
        """
        Args:
            elm: ELM327 interface
            tx_addr: CAN transmit address (e.g., 0x18DA30F1 for Honda EPS)
            rx_addr: CAN receive address (auto-calculated if 0)
            timeout: Response timeout in seconds
        """
        self.elm = elm
        self.tx_addr = tx_addr
        self.timeout = timeout

        # Auto-calculate RX address for ISO 15765 physical addressing
        if rx_addr == 0:
            if tx_addr > 0x7FF:  # 29-bit
                # Swap source/target in physical addressing
                # 18DA30F1 → 18DAF130 (swap bytes 2 and 3)
                self.rx_addr = (tx_addr & 0xFFFF0000) | \
                               ((tx_addr & 0xFF) << 8) | \
                               ((tx_addr >> 8) & 0xFF)
            else:  # 11-bit
                self.rx_addr = tx_addr + 8
        else:
            self.rx_addr = rx_addr

    def setup(self) -> None:
        """Configure ELM327 for UDS communication."""
        is_29bit = self.tx_addr > 0x7FF

        # Set CAN protocol
        if is_29bit:
            self.elm.set_can_29bit_500k()
        else:
            self.elm.set_can_11bit_500k()

        # Set transmit header
        self.elm.set_header(self.tx_addr, extended=is_29bit)

        # Set receive filter for our response address
        self.elm.set_can_receive_filter(self.rx_addr)

        # Enable ISO-TP flow control
        self.elm.set_flow_control(True)

        # Allow long messages
        self.elm.allow_long_messages(True)

        # Set timeout (FF = max ~1 second)
        self.elm.set_timeout(0xFF)

    def _request(self, service_id: int, sub_function: int = None,
                 data: bytes = b"") -> bytes:
        """Send a UDS request and return the response data."""
        # Build request
        req = bytes([service_id])
        if sub_function is not None:
            req += bytes([sub_function])
        req += data

        # Send via ISO-TP
        resp = self.elm.send_isotp(req, timeout=self.timeout)

        if resp is None:
            raise TimeoutError(f"No response for service 0x{service_id:02X}")

        # Check for negative response (0x7F)
        if len(resp) >= 3 and resp[0] == 0x7F:
            nrc = resp[2]
            # Handle "response pending" (0x78)
            if nrc == 0x78:
                # Wait and retry
                time.sleep(1.0)
                resp = self.elm.send_isotp(req, timeout=self.timeout * 2)
                if resp is None:
                    raise TimeoutError("No response after pending")
                if len(resp) >= 3 and resp[0] == 0x7F:
                    raise UDSError(resp[1], resp[2])
            else:
                raise UDSError(resp[1], nrc)

        # Verify positive response (service_id + 0x40)
        expected = service_id + 0x40
        if resp[0] != expected:
            raise ValueError(
                f"Unexpected response 0x{resp[0]:02X}, expected 0x{expected:02X}")

        return resp[1:]  # Return data after service ID

    # === UDS Services ===

    def tester_present(self) -> None:
        """Service 0x3E: TesterPresent."""
        self._request(0x3E, sub_function=0x00)

    def diagnostic_session_control(self, session_type: int) -> bytes:
        """Service 0x10: DiagnosticSessionControl."""
        return self._request(0x10, sub_function=session_type)

    def security_access(self, access_type: int, data: bytes = b"") -> bytes:
        """Service 0x27: SecurityAccess."""
        return self._request(0x27, sub_function=access_type, data=data)

    def read_data_by_identifier(self, did: int) -> bytes:
        """Service 0x22: ReadDataByIdentifier."""
        did_bytes = struct.pack(">H", did)
        resp = self._request(0x22, data=did_bytes)
        # Response: [DID_high, DID_low, data...]
        return resp[2:]  # Skip DID echo

    def write_data_by_identifier(self, did: int, data: bytes) -> bytes:
        """Service 0x2E: WriteDataByIdentifier."""
        did_bytes = struct.pack(">H", did)
        return self._request(0x2E, data=did_bytes + data)

    def ecu_reset(self, reset_type: int = 0x01) -> bytes:
        """Service 0x11: ECUReset."""
        return self._request(0x11, sub_function=reset_type)

    def read_dtc_info(self, sub_function: int = 0x01) -> bytes:
        """Service 0x19: ReadDTCInformation."""
        return self._request(0x19, sub_function=sub_function)

    def clear_dtc(self, group: int = 0xFFFFFF) -> bytes:
        """Service 0x14: ClearDiagnosticInformation."""
        group_bytes = struct.pack(">I", group)[1:]  # 3 bytes
        return self._request(0x14, data=group_bytes)

    def request_download(self, addr: int, size: int,
                         compression: int = 0, encrypting: int = 0) -> bytes:
        """Service 0x34: RequestDownload."""
        dfi = (compression << 4) | encrypting
        # addressAndLengthFormatIdentifier: 4 bytes addr, 4 bytes size
        alfid = 0x44
        data = bytes([dfi, alfid]) + struct.pack(">I", addr) + struct.pack(">I", size)
        return self._request(0x34, data=data)

    def transfer_data(self, block_counter: int, data: bytes) -> bytes:
        """Service 0x36: TransferData."""
        return self._request(0x36, data=bytes([block_counter]) + data)

    def request_transfer_exit(self) -> bytes:
        """Service 0x37: RequestTransferExit."""
        return self._request(0x37)
