"""
Serial transport layer for GODIAG GD101.
Handles raw serial communication over /dev/ttyACM0 (CDC ACM).
"""

import serial
import struct
import time
from typing import Optional

from .constants import CRC16_POLY


def crc16_modbus(data: bytes) -> int:
    """Calculate CRC-16/MODBUS checksum.

    Standard MODBUS CRC-16 with polynomial 0xA001 and init value 0xFFFF.
    """
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ CRC16_POLY
            else:
                crc >>= 1
    return crc & 0xFFFF


class GD101Transport:
    """Low-level serial transport for the GODIAG GD101 device."""

    DEFAULT_BAUDRATE = 115200  # Will be validated by probing
    COMMON_BAUDRATES = [9600, 19200, 38400, 57600, 115200, 230400, 500000, 921600]

    def __init__(self, port: str = "/dev/ttyACM0", baudrate: int = 0):
        self.port = port
        self.baudrate = baudrate or self.DEFAULT_BAUDRATE
        self.serial: Optional[serial.Serial] = None

    def open(self, timeout: float = 2.0) -> None:
        """Open serial connection to the GD101."""
        self.serial = serial.Serial(
            port=self.port,
            baudrate=self.baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=timeout,
            write_timeout=timeout,
        )
        self.serial.reset_input_buffer()
        self.serial.reset_output_buffer()

    def close(self) -> None:
        """Close serial connection."""
        if self.serial and self.serial.is_open:
            self.serial.close()
            self.serial = None

    def is_open(self) -> bool:
        return self.serial is not None and self.serial.is_open

    def send_raw(self, data: bytes) -> int:
        """Send raw bytes to the device. Returns bytes written."""
        if not self.is_open():
            raise RuntimeError("Port not open")
        return self.serial.write(data)

    def recv_raw(self, size: int, timeout: Optional[float] = None) -> bytes:
        """Receive raw bytes from the device."""
        if not self.is_open():
            raise RuntimeError("Port not open")
        old_timeout = self.serial.timeout
        if timeout is not None:
            self.serial.timeout = timeout
        try:
            data = self.serial.read(size)
            return data
        finally:
            if timeout is not None:
                self.serial.timeout = old_timeout

    def recv_until_idle(self, timeout: float = 0.5, chunk: int = 64) -> bytes:
        """Read all available data until no more arrives within timeout."""
        if not self.is_open():
            raise RuntimeError("Port not open")
        result = bytearray()
        self.serial.timeout = timeout
        while True:
            data = self.serial.read(chunk)
            if not data:
                break
            result.extend(data)
        return bytes(result)

    def send_frame(self, data: bytes) -> None:
        """Send a frame with CRC-16/MODBUS checksum appended."""
        crc = crc16_modbus(data)
        # CRC is appended as high byte first, then low byte
        # (from RE: buffer[len] = crc>>8, buffer[len+1] = crc&0xff)
        frame = data + struct.pack(">H", crc)
        self.send_raw(frame)

    def recv_frame(self, max_size: int = 256, timeout: float = 2.0) -> Optional[bytes]:
        """Receive a frame and validate CRC-16/MODBUS checksum."""
        raw = self.recv_raw(max_size, timeout=timeout)
        if len(raw) < 3:  # minimum: 1 byte data + 2 bytes CRC
            return None
        data = raw[:-2]
        received_crc = struct.unpack(">H", raw[-2:])[0]
        calculated_crc = crc16_modbus(data)
        if received_crc != calculated_crc:
            # Try little-endian CRC
            received_crc_le = struct.unpack("<H", raw[-2:])[0]
            if received_crc_le != calculated_crc:
                return None  # CRC mismatch
        return data

    def send_at_command(self, cmd: str, timeout: float = 2.0) -> str:
        """Send an ELM327 AT command and return response."""
        if not self.is_open():
            raise RuntimeError("Port not open")
        self.serial.reset_input_buffer()
        self.serial.write((cmd + "\r").encode("ascii"))

        # Wait for the ELM327 prompt character '>'
        result = bytearray()
        deadline = time.time() + timeout
        while time.time() < deadline:
            waiting = self.serial.in_waiting
            if waiting > 0:
                chunk = self.serial.read(waiting)
                result.extend(chunk)
                if b">" in result:
                    break
            else:
                time.sleep(0.05)

        return result.decode("ascii", errors="replace").strip()

    def probe_baudrate(self) -> Optional[int]:
        """Try common baud rates and return the one that gets a response."""
        for baud in self.COMMON_BAUDRATES:
            try:
                self.close()
                self.baudrate = baud
                self.open(timeout=1.0)
                # Try ELM327 reset
                response = self.send_at_command("ATZ", timeout=2.0)
                if response and ("ELM" in response or "OK" in response or ">" in response):
                    print(f"  [+] Device responded at {baud} baud (ELM327 mode)")
                    return baud
                # Try binary probe — send a readmode-like frame
                self.serial.reset_input_buffer()
                test_frame = bytes(16)  # zeros
                crc = crc16_modbus(test_frame)
                self.send_raw(test_frame + struct.pack(">H", crc))
                resp = self.recv_raw(64, timeout=1.0)
                if resp:
                    print(f"  [+] Device responded at {baud} baud (binary mode)")
                    print(f"      Response: {resp.hex()}")
                    return baud
            except (serial.SerialException, OSError):
                continue
        return None
