"""Memory-Mapped Peripheral Register Bank.

Implements a 16-register (64-byte) Memory-Mapped I/O address space spanning
four hardware blocks:
  - 0x00..0x0C : Keyboard / PS2 Input Controller
  - 0x10..0x1C : Programmable Interval Timer (PIT)
  - 0x20..0x2C : UART Serial Transceiver
  - 0x30..0x3C : Nested Vectored Interrupt Controller (NVIC/PIC)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


# Keyboard Peripheral Register Addresses (backward-compatible primary names)
DATA_REG = 0x00
STATUS_REG = 0x04
CONTROL_REG = 0x08
INTERRUPT_REG = 0x0C

# Programmable Timer Register Addresses
TMR_COUNT_REG = 0x10
TMR_STATUS_REG = 0x14
TMR_CONTROL_REG = 0x18
TMR_IRQ_REG = 0x1C

# UART Peripheral Register Addresses
UART_DATA_REG = 0x20
UART_STATUS_REG = 0x24
UART_CONTROL_REG = 0x28
UART_IRQ_REG = 0x2C

# Interrupt Controller (NVIC/PIC) Register Addresses
INTC_IPR_REG = 0x30   # Interrupt Pending Register (Bit0=Timer, Bit1=Kbd, Bit2=UART)
INTC_IER_REG = 0x34   # Interrupt Enable Register (Bitmask)
INTC_IAR_REG = 0x38   # Interrupt Acknowledge / Active Vector
INTC_PRIO_REG = 0x3C  # Priority Arbitration / Highest Active IRQ

# Bit masks for Keyboard STATUS_REG (0x04)
KBD_STAT_READY = 1 << 0
KBD_STAT_BUSY = 1 << 1
KBD_STAT_IRQ_PEND = 1 << 2
KBD_STAT_OVERRUN = 1 << 3
KBD_STAT_CONNECTED = 1 << 4

# Bit masks for Keyboard CONTROL_REG (0x08)
KBD_CTRL_ENABLE = 1 << 0
KBD_CTRL_IRQ_EN = 1 << 1
KBD_CTRL_POLL_MODE = 1 << 2
KBD_CTRL_FIFO_EN = 1 << 3
KBD_CTRL_RESET = 1 << 4

# Bit masks for Timer STATUS_REG (0x14) & CONTROL_REG (0x18)
TMR_STAT_TIMEOUT = 1 << 0
TMR_STAT_RUNNING = 1 << 1
TMR_STAT_IRQ_PEND = 1 << 2

TMR_CTRL_ENABLE = 1 << 0
TMR_CTRL_IRQ_EN = 1 << 1
TMR_CTRL_AUTO_RELOAD = 1 << 2

# Bit masks for UART STATUS_REG (0x24) & CONTROL_REG (0x28)
UART_STAT_RX_READY = 1 << 0
UART_STAT_TX_EMPTY = 1 << 1
UART_STAT_IRQ_PEND = 1 << 2
UART_STAT_OVERRUN = 1 << 3

UART_CTRL_ENABLE = 1 << 0
UART_CTRL_IRQ_EN = 1 << 1
UART_CTRL_LOOPBACK = 1 << 2


@dataclass(frozen=True)
class RegisterMeta:
    address: int
    name: str
    block: str
    access: str
    description: str
    bit_labels: Dict[int, str]
    default: int = 0


REGISTER_MAP: List[RegisterMeta] = [
    RegisterMeta(
        DATA_REG, "KBD_DATA_REG", "KEYBOARD", "RO/HW",
        "Holds ASCII / scancode byte from Keyboard RX FIFO",
        {0: "D0", 1: "D1", 2: "D2", 3: "D3", 4: "D4", 5: "D5", 6: "D6", 7: "D7"},
    ),
    RegisterMeta(
        STATUS_REG, "KBD_STATUS_REG", "KEYBOARD", "RO/W1C",
        "Keyboard peripheral readiness, overrun & IRQ status flags",
        {0: "RX_READY", 1: "BUSY", 2: "IRQ_PEND", 3: "OVERRUN", 4: "CONNECTED", 5: "FIFO_0", 6: "FIFO_1", 7: "FIFO_2"},
        default=KBD_STAT_CONNECTED,
    ),
    RegisterMeta(
        CONTROL_REG, "KBD_CONTROL_REG", "KEYBOARD", "RW",
        "Keyboard enable, IRQ mask, polling mode & FIFO control",
        {0: "DEV_EN", 1: "IRQ_EN", 2: "POLL_MODE", 3: "FIFO_EN", 4: "SOFT_RST", 5: "RSV5", 6: "RSV6", 7: "RSV7"},
        default=KBD_CTRL_ENABLE | KBD_CTRL_IRQ_EN | KBD_CTRL_FIFO_EN,
    ),
    RegisterMeta(
        INTERRUPT_REG, "KBD_IRQ_REG", "KEYBOARD", "RW",
        "Keyboard interrupt request/acknowledge & vector (0x21)",
        {0: "IRQ_REQ", 1: "IRQ_ACK", 2: "MASKED", 3: "RSV3", 4: "VEC0", 5: "VEC1", 6: "VEC2", 7: "VEC3"},
    ),
    RegisterMeta(
        TMR_COUNT_REG, "TMR_COUNT_REG", "TIMER", "RW",
        "Current programmable timer countdown / reload value",
        {0: "C0", 1: "C1", 2: "C2", 3: "C3", 4: "C4", 5: "C5", 6: "C6", 7: "C7"},
        default=4,
    ),
    RegisterMeta(
        TMR_STATUS_REG, "TMR_STATUS_REG", "TIMER", "RO/W1C",
        "Timer timeout flag, running indicator & pending IRQ",
        {0: "TIMEOUT", 1: "RUNNING", 2: "IRQ_PEND", 3: "RSV3", 4: "RSV4", 5: "RSV5", 6: "RSV6", 7: "RSV7"},
    ),
    RegisterMeta(
        TMR_CONTROL_REG, "TMR_CONTROL_REG", "TIMER", "RW",
        "Timer enable, interrupt enable & auto-reload mode",
        {0: "TMR_EN", 1: "IRQ_EN", 2: "AUTO_RLD", 3: "RSV3", 4: "RSV4", 5: "RSV5", 6: "RSV6", 7: "RSV7"},
        default=TMR_CTRL_ENABLE | TMR_CTRL_IRQ_EN | TMR_CTRL_AUTO_RELOAD,
    ),
    RegisterMeta(
        TMR_IRQ_REG, "TMR_IRQ_REG", "TIMER", "RW",
        "Timer interrupt request/acknowledge & vector (0x20)",
        {0: "IRQ_REQ", 1: "IRQ_ACK", 2: "MASKED", 3: "RSV3", 4: "VEC0", 5: "VEC1", 6: "VEC2", 7: "VEC3"},
    ),
    RegisterMeta(
        UART_DATA_REG, "UART_DATA_REG", "UART", "RW",
        "Serial UART RX/TX 8-bit character frame buffer",
        {0: "D0", 1: "D1", 2: "D2", 3: "D3", 4: "D4", 5: "D5", 6: "D6", 7: "D7"},
    ),
    RegisterMeta(
        UART_STATUS_REG, "UART_STATUS_REG", "UART", "RO/W1C",
        "UART RX ready, TX empty, overrun & pending IRQ status",
        {0: "RX_READY", 1: "TX_EMPTY", 2: "IRQ_PEND", 3: "OVERRUN", 4: "RSV4", 5: "RSV5", 6: "RSV6", 7: "RSV7"},
        default=UART_STAT_TX_EMPTY,
    ),
    RegisterMeta(
        UART_CONTROL_REG, "UART_CONTROL_REG", "UART", "RW",
        "UART transceiver enable, RX IRQ enable & loopback test",
        {0: "UART_EN", 1: "IRQ_EN", 2: "LOOPBACK", 3: "RSV3", 4: "RSV4", 5: "RSV5", 6: "RSV6", 7: "RSV7"},
        default=UART_CTRL_ENABLE | UART_CTRL_IRQ_EN,
    ),
    RegisterMeta(
        UART_IRQ_REG, "UART_IRQ_REG", "UART", "RW",
        "UART interrupt request/acknowledge & vector (0x22)",
        {0: "IRQ_REQ", 1: "IRQ_ACK", 2: "MASKED", 3: "RSV3", 4: "VEC0", 5: "VEC1", 6: "VEC2", 7: "VEC3"},
    ),
    RegisterMeta(
        INTC_IPR_REG, "INTC_IPR", "INTC", "RO",
        "Interrupt Pending Register (Bit0=Timer, Bit1=Kbd, Bit2=UART)",
        {0: "IRQ0_TMR", 1: "IRQ1_KBD", 2: "IRQ2_UART", 3: "RSV3", 4: "RSV4", 5: "RSV5", 6: "RSV6", 7: "GLOBAL_PEND"},
    ),
    RegisterMeta(
        INTC_IER_REG, "INTC_IER", "INTC", "RW",
        "Interrupt Enable Mask Register (Bit7=Global IE)",
        {0: "EN_IRQ0", 1: "EN_IRQ1", 2: "EN_IRQ2", 3: "RSV3", 4: "RSV4", 5: "RSV5", 6: "RSV6", 7: "GLOBAL_IE"},
        default=0b10000111,
    ),
    RegisterMeta(
        INTC_IAR_REG, "INTC_IAR", "INTC", "RW",
        "Interrupt Acknowledge / Active Vector ID (0x20/0x21/0x22)",
        {0: "VEC0", 1: "VEC1", 2: "VEC2", 3: "VEC3", 4: "VEC4", 5: "VEC5", 6: "VEC6", 7: "ACTIVE"},
    ),
    RegisterMeta(
        INTC_PRIO_REG, "INTC_PRIO", "INTC", "RO",
        "Priority Arbiter Winning Channel (0=Timer > 1=Kbd > 2=UART)",
        {0: "WIN0", 1: "WIN1", 2: "WIN_VALID", 3: "PREEMPT", 4: "CNT0", 5: "CNT1", 6: "CNT2", 7: "CNT3"},
    ),
]

META_BY_ADDR: Dict[int, RegisterMeta] = {m.address: m for m in REGISTER_MAP}


@dataclass
class BusTransaction:
    cycle: int
    master: str
    op: str
    address: int
    register_name: str
    value: int
    previous_value: int


class MemoryMappedRegisters:
    """8-bit Memory-Mapped Register Bank with bitfield helpers and bus tracing."""

    def __init__(self) -> None:
        self.registers: Dict[int, int] = {m.address: m.default for m in REGISTER_MAP}
        self.last_modified_cycle: Dict[int, int] = {m.address: 0 for m in REGISTER_MAP}
        self.read_count: int = 0
        self.write_count: int = 0
        self.current_cycle: int = 0
        self.bus_log: List[BusTransaction] = []

    def reset(self) -> None:
        self.registers = {m.address: m.default for m in REGISTER_MAP}
        self.last_modified_cycle = {m.address: 0 for m in REGISTER_MAP}
        self.read_count = 0
        self.write_count = 0
        self.current_cycle = 0
        self.bus_log.clear()

    def set_cycle(self, cycle: int) -> None:
        self.current_cycle = cycle

    def read(self, address: int, master: str = "CPU", record_bus: bool = True) -> int:
        if address not in self.registers:
            raise ValueError(f"Invalid register address: {address:#04x}")
        val = self.registers[address]
        if record_bus:
            self.read_count += 1
            self.bus_log.append(
                BusTransaction(
                    cycle=self.current_cycle,
                    master=master,
                    op="READ",
                    address=address,
                    register_name=META_BY_ADDR[address].name,
                    value=val,
                    previous_value=val,
                )
            )
            if len(self.bus_log) > 120:
                self.bus_log = self.bus_log[-120:]
        return val

    def write(self, address: int, value: int, master: str = "HW", record_bus: bool = True) -> None:
        if address not in self.registers:
            raise ValueError(f"Invalid register address: {address:#04x}")
        if not isinstance(value, int) or not 0 <= value <= 255:
            raise ValueError("Register value must be an integer between 0 and 255")

        prev = self.registers[address]
        self.registers[address] = value
        self.last_modified_cycle[address] = self.current_cycle
        if record_bus:
            self.write_count += 1
            self.bus_log.append(
                BusTransaction(
                    cycle=self.current_cycle,
                    master=master,
                    op="WRITE",
                    address=address,
                    register_name=META_BY_ADDR[address].name,
                    value=value,
                    previous_value=prev,
                )
            )
            if len(self.bus_log) > 120:
                self.bus_log = self.bus_log[-120:]

    def set_bits(self, address: int, mask: int, master: str = "HW", record_bus: bool = False) -> int:
        val = self.registers[address] | (mask & 0xFF)
        self.write(address, val, master=master, record_bus=record_bus)
        return val

    def clear_bits(self, address: int, mask: int, master: str = "HW", record_bus: bool = False) -> int:
        val = self.registers[address] & (~mask & 0xFF)
        self.write(address, val, master=master, record_bus=record_bus)
        return val

    def get_bit(self, address: int, bit: int) -> int:
        return (self.registers[address] >> bit) & 1

    def snapshot(self) -> List[dict]:
        rows: List[dict] = []
        for meta in REGISTER_MAP:
            val = self.registers[meta.address]
            bits = [
                {
                    "bit": b,
                    "label": meta.bit_labels.get(b, f"B{b}"),
                    "value": (val >> b) & 1,
                }
                for b in range(7, -1, -1)
            ]
            rows.append(
                {
                    "address": meta.address,
                    "address_hex": f"{meta.address:#04x}",
                    "name": meta.name,
                    "block": meta.block,
                    "access": meta.access,
                    "description": meta.description,
                    "value": val,
                    "hex": f"{val:#04x}",
                    "binary": f"{val:08b}",
                    "ascii": chr(val) if 32 <= val <= 126 else "",
                    "last_cycle": self.last_modified_cycle[meta.address],
                    "bits": bits,
                }
            )
        return rows

    def display_registers(self) -> None:
        print("\n----- MEMORY-MAPPED REGISTER BANK -----")
        for meta in REGISTER_MAP[:4]:
            val = self.registers[meta.address]
            print(f"{meta.name:<16} ({meta.address:#04x}) | {val:#04x} | 0b{val:08b} | dec={val}")


if __name__ == "__main__":
    memory = MemoryMappedRegisters()
    memory.write(DATA_REG, 65)
    result = memory.read(DATA_REG)
    print("Data stored:", result)
    memory.display_registers()
