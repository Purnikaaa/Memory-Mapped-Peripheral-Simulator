"""Hardware Peripheral Models (Keyboard, Programmable Timer, UART).

Each peripheral models realistic hardware behavior:
  - KeyboardPeripheral: 16-byte RX FIFO, connect/disconnect, overrun detection.
  - TimerPeripheral: Programmable reload interval, tick counter, auto-reload.
  - UARTPeripheral: Serial RX buffer & TX echo tracking with framing metadata.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Deque, List, Optional


@dataclass
class PeripheralEvent:
    source: str
    data: int
    label: str
    overrun: bool = False


class KeyboardPeripheral:
    """Memory-mapped Keyboard / PS2 Input Device with 16-byte RX FIFO."""

    def __init__(self, fifo_capacity: int = 16) -> None:
        self.connected: bool = True
        self.fifo_capacity: int = fifo_capacity
        self.fifo: Deque[int] = deque()
        self.last_key: Optional[str] = None
        self.last_ascii: Optional[int] = None
        self.event_count: int = 0
        self.overrun_count: int = 0
        self.fifo_enabled: bool = True

    def reset(self) -> None:
        self.fifo.clear()
        self.last_key = None
        self.last_ascii = None
        self.event_count = 0
        self.overrun_count = 0
        self.connected = True
        self.fifo_enabled = True

    def press_key(self, key: str, verbose: bool = True) -> Optional[int]:
        if not self.connected:
            if verbose:
                print("Keyboard is disconnected!")
            return None

        if not isinstance(key, str) or len(key) != 1:
            if verbose:
                print("Please enter a single character.")
            return None

        code = ord(key) & 0xFF
        self.last_key = key
        self.last_ascii = code
        self.event_count += 1

        if self.fifo_enabled:
            if len(self.fifo) >= self.fifo_capacity:
                self.overrun_count += 1
            else:
                self.fifo.append(code)
        else:
            if len(self.fifo) >= 1:
                self.overrun_count += 1
                self.fifo.clear()
            self.fifo.append(code)

        if verbose:
            print(f"Keyboard Event: Key '{key}' pressed | ASCII: {code}")

        return code

    def pop_data(self) -> Optional[int]:
        if not self.fifo:
            return None
        return self.fifo.popleft()

    def peek_data(self) -> Optional[int]:
        if not self.fifo:
            return None
        return self.fifo[0]


class TimerPeripheral:
    """Programmable Interval Timer (PIT) Peripheral."""

    def __init__(self, reload_value: int = 4) -> None:
        self.enabled: bool = True
        self.auto_reload: bool = True
        self.reload_value: int = max(1, min(255, reload_value))
        self.counter: int = self.reload_value
        self.timeout_count: int = 0

    def reset(self) -> None:
        self.enabled = True
        self.auto_reload = True
        self.reload_value = 4
        self.counter = self.reload_value
        self.timeout_count = 0

    def set_reload(self, value: int) -> None:
        self.reload_value = max(1, min(255, value))
        self.counter = self.reload_value

    def tick(self) -> bool:
        """Advance timer by 1 clock tick. Returns True if timer expired."""
        if not self.enabled:
            return False
        if self.counter > 0:
            self.counter -= 1
        if self.counter == 0:
            self.timeout_count += 1
            if self.auto_reload:
                self.counter = self.reload_value
            return True
        return False


class UARTPeripheral:
    """UART Serial Peripheral with RX FIFO and TX Log."""

    def __init__(self, fifo_capacity: int = 16) -> None:
        self.enabled: bool = True
        self.fifo_capacity: int = fifo_capacity
        self.rx_fifo: Deque[int] = deque()
        self.tx_history: List[str] = []
        self.rx_count: int = 0
        self.overrun_count: int = 0
        self.baud_rate: int = 115200

    def reset(self) -> None:
        self.enabled = True
        self.rx_fifo.clear()
        self.tx_history.clear()
        self.rx_count = 0
        self.overrun_count = 0

    def receive_byte(self, byte_val: int) -> bool:
        if not self.enabled:
            return False
        val = byte_val & 0xFF
        self.rx_count += 1
        if len(self.rx_fifo) >= self.fifo_capacity:
            self.overrun_count += 1
            return False
        self.rx_fifo.append(val)
        return True

    def pop_rx(self) -> Optional[int]:
        if not self.rx_fifo:
            return None
        return self.rx_fifo.popleft()


if __name__ == "__main__":
    keyboard = KeyboardPeripheral()
    keyboard.press_key("A")
