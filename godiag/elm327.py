"""
ELM327 AT command interface for GODIAG GD101.

Implements OBD-II and CAN/UDS communication via standard ELM327 AT commands.
"""

import time
import struct
from typing import Optional, List

from .transport import GD101Transport


class ELM327:
    """ELM327 AT command interface."""

    def __init__(self, transport: GD101Transport):
        self.transport = transport
        self.echo_off = False
        self.protocol = None
        self.headers_on = False

    def _send(self, cmd: str, timeout: float = 2.0) -> str:
        """Send AT command and return cleaned response."""
        resp = self.transport.send_at_command(cmd, timeout=timeout)
        # Strip echo if present
        lines = resp.replace("\r\r", "\r").split("\r")
        lines = [l.strip() for l in lines if l.strip() and l.strip() != ">"]
        # Remove echo line
        if lines and lines[0].replace(" ", "") == cmd.replace(" ", ""):
            lines = lines[1:]
        return "\r".join(lines)

    def _send_ok(self, cmd: str) -> bool:
        """Send command and check for OK response."""
        resp = self._send(cmd)
        return "OK" in resp

    # === Initialization ===

    def init(self) -> dict:
        """Initialize the ELM327 device. Returns device info."""
        info = {}

        # Reset
        resp = self._send("ATZ", timeout=3.0)
        info["version"] = resp

        # Echo off
        self._send_ok("ATE0")
        self.echo_off = True

        # Linefeed off
        self._send_ok("ATL0")

        # Headers on (we need them for CAN ID)
        self._send_ok("ATH1")
        self.headers_on = True

        # Spaces on (easier parsing)
        self._send_ok("ATS1")

        # Read voltage
        info["voltage"] = self._send("ATRV")

        # Device description
        info["description"] = self._send("AT@1")

        # Device ID
        info["device_id"] = self._send("AT@2")

        return info

    # === Protocol Selection ===

    def set_protocol(self, protocol: int) -> bool:
        """Set OBD protocol.

        Common protocols:
            0 = Auto
            1 = SAE J1850 PWM
            2 = SAE J1850 VPW
            3 = ISO 9141-2
            4 = ISO 14230-4 KWP (5 baud init)
            5 = ISO 14230-4 KWP (fast init)
            6 = ISO 15765-4 CAN (11-bit, 500kbps)
            7 = ISO 15765-4 CAN (29-bit, 500kbps)
            8 = ISO 15765-4 CAN (11-bit, 250kbps)
            9 = ISO 15765-4 CAN (29-bit, 250kbps)
            A = SAE J1939 CAN (29-bit, 250kbps)
            B = User1 CAN (11-bit, 125kbps)
            C = User2 CAN (50kbps)
        """
        result = self._send_ok(f"ATSP{protocol:X}")
        if result:
            self.protocol = protocol
        return result

    def set_can_29bit_500k(self) -> bool:
        """Set protocol to ISO 15765-4 CAN, 29-bit, 500kbps."""
        return self.set_protocol(7)

    def set_can_11bit_500k(self) -> bool:
        """Set protocol to ISO 15765-4 CAN, 11-bit, 500kbps."""
        return self.set_protocol(6)

    # === CAN Configuration ===

    def set_header(self, header: int, extended: bool = False) -> bool:
        """Set CAN transmit header (arbitration ID).

        For 29-bit CAN IDs like 0x18DA30F1, use:
            set_header(0x18DA30F1, extended=True)
        """
        if extended:
            # ATCP sets the priority/type byte, ATSH sets the rest
            cp = (header >> 24) & 0xFF
            sh = header & 0x00FFFFFF
            self._send_ok(f"ATCP{cp:02X}")
            return self._send_ok(f"ATSH{sh:06X}")
        else:
            return self._send_ok(f"ATSH{header:03X}")

    def set_can_receive_filter(self, filter_id: int, mask: int = 0x1FFFFFFF) -> bool:
        """Set CAN receive filter and mask."""
        self._send_ok(f"ATCF{filter_id:08X}")
        return self._send_ok(f"ATCM{mask:08X}")

    def set_flow_control(self, enable: bool = True) -> bool:
        """Enable/disable CAN flow control (for ISO-TP multi-frame)."""
        return self._send_ok(f"ATCFC{1 if enable else 0}")

    def set_timeout(self, timeout_4ms: int = 50) -> bool:
        """Set response timeout in units of 4ms. Default 50 = 200ms."""
        return self._send_ok(f"ATST{timeout_4ms:02X}")

    def allow_long_messages(self, enable: bool = True) -> bool:
        """Allow messages longer than 7 bytes (needed for ISO-TP)."""
        return self._send_ok(f"ATAL" if enable else "ATNL")

    # === Data Transmission ===

    def send_raw(self, hex_data: str, timeout: float = 3.0) -> List[str]:
        """Send raw hex data and return response lines.

        Returns list of hex response strings (without headers if ATH0,
        with headers if ATH1).
        """
        resp = self._send(hex_data, timeout=timeout)
        lines = resp.split("\r")
        result = []
        for line in lines:
            line = line.strip()
            if line and line != ">" and not line.startswith("SEARCHING") \
               and line != "NO DATA" and line != "CAN ERROR" \
               and line != "?" and not line.startswith("UNABLE"):
                result.append(line)
        return result

    def send_can(self, data: bytes, timeout: float = 3.0) -> Optional[bytes]:
        """Send CAN data and return first response as bytes.

        Handles ISO-TP single-frame format automatically.
        """
        hex_str = data.hex().upper()
        # Add spaces between bytes for ELM327
        hex_str = " ".join(hex_str[i:i+2] for i in range(0, len(hex_str), 2))

        responses = self.send_raw(hex_str, timeout=timeout)
        if not responses:
            return None

        # Parse first response
        # With headers on, format is: "HEADER DATA DATA DATA"
        # Without headers: "DATA DATA DATA"
        first = responses[0].replace(" ", "")

        # If headers are on, skip the header bytes
        if self.headers_on:
            # For 29-bit CAN: 8 hex chars header
            # For 11-bit CAN: 6 hex chars header
            if self.protocol in (7, 9):  # 29-bit
                first = first[8:]  # Skip 4-byte header
            elif self.protocol in (6, 8):  # 11-bit
                first = first[6:]  # Skip 3-byte header

        try:
            return bytes.fromhex(first)
        except ValueError:
            return None

    # === ISO-TP / UDS ===

    def send_isotp(self, data: bytes, timeout: float = 5.0) -> Optional[bytes]:
        """Send ISO-TP message and return response.

        Handles single-frame and multi-frame automatically via ELM327's
        built-in ISO-TP support (CAN flow control).
        """
        # ELM327 handles ISO-TP framing automatically when:
        # - Protocol is set to ISO 15765 (6, 7, 8, 9)
        # - CAN flow control is enabled (ATCFC1)
        # - Allow long messages is on (ATAL)
        #
        # Just send the raw UDS payload and ELM327 wraps it in ISO-TP.
        hex_str = " ".join(f"{b:02X}" for b in data)
        responses = self.send_raw(hex_str, timeout=timeout)

        if not responses:
            return None

        # For multi-frame responses, ELM327 reassembles them
        # and presents as consecutive lines
        all_data = ""
        for resp in responses:
            clean = resp.replace(" ", "")
            if self.headers_on:
                if self.protocol in (7, 9):
                    clean = clean[8:]
                elif self.protocol in (6, 8):
                    clean = clean[6:]
            all_data += clean

        try:
            raw = bytes.fromhex(all_data)
        except ValueError:
            return None

        # ISO-TP: first byte is PCI
        # Single frame: 0x0N where N = length
        # First frame:  0x1N NN
        # Consecutive:  0x2N
        if not raw:
            return None

        pci = raw[0] >> 4
        if pci == 0:
            # Single frame
            length = raw[0] & 0x0F
            return raw[1:1+length]
        elif pci == 1:
            # Multi-frame (ELM327 should have reassembled)
            length = ((raw[0] & 0x0F) << 8) | raw[1]
            return raw[2:2+length]
        else:
            # Return raw data
            return raw

    # === Convenience ===

    def read_voltage(self) -> str:
        return self._send("ATRV")

    def describe_protocol(self) -> str:
        return self._send("ATDP")

    def close(self) -> None:
        """Close protocol and reset."""
        self._send("ATPC")
        self.transport.close()
