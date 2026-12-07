"""CPU Core Model for Memory-Mapped Peripheral Interaction.

Models internal processor registers (PC, SP, R0, PSR), interrupt call stack,
nested preemption, firmware disassembly cursor, wait-states, and MMIO bus R/W.
"""

from __future__ import annotations

from typing import Dict, List
from registers import MemoryMappedRegisters


FIRMWARE_LISTING: List[Dict[str, str]] = [
    {"addr": "0x1000", "asm": "WFI",               "comment": "Wait For Interrupt (Low-power main loop)"},
    {"addr": "0x1004", "asm": "LDR  R1, [0x04]",   "comment": "Polling: Read KBD_STATUS_REG"},
    {"addr": "0x1008", "asm": "TST  R1, #0x01",    "comment": "Polling: Check RX_READY bit"},
    {"addr": "0x100c", "asm": "BEQ  0x1004",       "comment": "Polling: Spin while buffer empty"},
    {"addr": "0x2000", "asm": "PUSH {R0, PSR}",    "comment": "ISR_TIMER (Vec 0x20, Prio 0): Save context"},
    {"addr": "0x2004", "asm": "LDR  R0, [0x10]",   "comment": "ISR_TIMER: Read TMR_COUNT_REG"},
    {"addr": "0x2008", "asm": "STR  #0, [0x38]",   "comment": "ISR_TIMER: Write EOI -> INTC_IAR"},
    {"addr": "0x200c", "asm": "IRET",              "comment": "ISR_TIMER: Restore PC/PSR"},
    {"addr": "0x2040", "asm": "PUSH {R0, PSR}",    "comment": "ISR_KBD (Vec 0x21, Prio 1): Save context"},
    {"addr": "0x2044", "asm": "LDR  R0, [0x00]",   "comment": "ISR_KBD: Read KBD_DATA_REG"},
    {"addr": "0x2048", "asm": "STR  R0, [0x20]",   "comment": "ISR_KBD: Optional Echo -> UART_DATA_REG"},
    {"addr": "0x204c", "asm": "STR  #0, [0x38]",   "comment": "ISR_KBD: Write EOI & clear STATUS"},
    {"addr": "0x2050", "asm": "IRET",              "comment": "ISR_KBD: Restore PC/PSR"},
    {"addr": "0x2080", "asm": "PUSH {R0, PSR}",    "comment": "ISR_UART (Vec 0x22, Prio 2): Save context"},
    {"addr": "0x2084", "asm": "LDR  R0, [0x20]",   "comment": "ISR_UART: Read UART_DATA_REG"},
    {"addr": "0x2088", "asm": "STR  #0, [0x38]",   "comment": "ISR_UART: Write EOI -> INTC_IAR"},
    {"addr": "0x208c", "asm": "IRET",              "comment": "ISR_UART: Restore PC/PSR"},
]


class CPU:
    """Simulated CPU interacting with Memory-Mapped Peripheral Registers."""

    def __init__(self, memory: MemoryMappedRegisters) -> None:
        self.memory = memory
        self.operation_log: List[str] = []
        self.reset()

    def reset(self) -> None:
        self.pc: int = 0x1000
        self.sp: int = 0xFFFC
        self.r0: int = 0x00
        self.psr: int = 0x01  # Bit 0 = Interrupt Enable Flag (IF)
        self.state: str = "IDLE"  # IDLE | POLLING | IRQ_ACK | ISR_EXEC | MMIO_READ | EOI
        self.mode: str = "INTERRUPT"  # INTERRUPT | POLLING
        self.wait_states: int = 0
        self.active_vector: int = 0x00
        self.call_stack: List[Dict[str, str]] = [
            {"frame": "MAIN_THREAD", "pc": "0x1000", "vector": "NONE", "prio": "-"}
        ]
        self.total_cycles: int = 0
        self.useful_cycles: int = 0
        self.isr_cycles: int = 0
        self.polling_cycles: int = 0
        self.idle_cycles: int = 0
        self.wait_cycles: int = 0
        self.operation_log.clear()

    def read_register(self, address: int, verbose: bool = True) -> int:
        value = self.memory.read(address, master="CPU", record_bus=True)
        self.r0 = value
        message = f"CPU READ: Address {address:#04x} -> Value {value:#04x}"
        self.operation_log.append(message)
        if len(self.operation_log) > 100:
            self.operation_log = self.operation_log[-100:]
        if verbose:
            print(message)
        return value

    def write_register(self, address: int, value: int, verbose: bool = True) -> None:
        self.memory.write(address, value, master="CPU", record_bus=True)
        message = f"CPU WRITE: Value {value:#04x} -> Address {address:#04x}"
        self.operation_log.append(message)
        if len(self.operation_log) > 100:
            self.operation_log = self.operation_log[-100:]
        if verbose:
            print(message)

    def save_context(self, vector: int, name: str = "ISR", priority: int = 0) -> None:
        # Save interrupted PC in top frame before pushing nested ISR
        if self.call_stack:
            self.call_stack[-1]["pc"] = f"{self.pc:#06x}"
        self.sp -= 4
        self.active_vector = vector
        isr_base = 0x2000 + ((vector - 0x20) * 0x40)
        self.pc = isr_base
        self.state = "IRQ_ACK"
        self.call_stack.append(
            {
                "frame": f"ISR_{name.upper()}",
                "pc": f"{self.pc:#06x}",
                "vector": f"{vector:#04x}",
                "prio": str(priority),
            }
        )

    def restore_context(self) -> None:
        self.sp = min(0xFFFC, self.sp + 4)
        if len(self.call_stack) > 1:
            self.call_stack.pop()
        top = self.call_stack[-1]
        self.pc = int(top["pc"], 16)
        vec = top["vector"]
        self.active_vector = int(vec, 16) if vec != "NONE" else 0x00
        self.state = "IDLE" if len(self.call_stack) == 1 else "ISR_EXEC"

    def snapshot(self) -> dict:
        return {
            "pc": f"{self.pc:#06x}",
            "sp": f"{self.sp:#06x}",
            "r0": self.r0,
            "r0_hex": f"{self.r0:#04x}",
            "r0_char": chr(self.r0) if 32 <= self.r0 <= 126 else "",
            "psr": f"{self.psr:#04x}",
            "state": self.state,
            "mode": self.mode,
            "wait_states": self.wait_states,
            "nesting_depth": max(0, len(self.call_stack) - 1),
            "call_stack": list(self.call_stack),
            "firmware": FIRMWARE_LISTING,
            "active_vector": f"{self.active_vector:#04x}" if self.active_vector else "NONE",
            "total_cycles": self.total_cycles,
            "useful_cycles": self.useful_cycles,
            "isr_cycles": self.isr_cycles,
            "polling_cycles": self.polling_cycles,
            "idle_cycles": self.idle_cycles,
            "wait_cycles": self.wait_cycles,
        }


if __name__ == "__main__":
    memory = MemoryMappedRegisters()
    processor = CPU(memory)
    processor.write_register(0x00, 65)
    processor.read_register(0x00)
    memory.display_registers()
