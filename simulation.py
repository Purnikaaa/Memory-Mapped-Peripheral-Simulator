"""Cycle-Accurate Memory-Mapped Peripheral & Interrupt Simulation Engine.

Models:
  - 16 MMIO registers (Keyboard, Timer, UART, NVIC)
  - 5-stage micro-pipeline (T1 Latch -> T2 IRQ/Poll -> T3 Ack -> T4 MMIO Read -> T5 EOI)
  - Live Firmware PC disassembly tracking & nested ISR preemption
  - Configurable APB bus wait-states (0..3 cycles) & Keyboard-to-UART echo
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from cpu import CPU
from interrupts import CHANNELS, InterruptController
from peripheral import KeyboardPeripheral, TimerPeripheral, UARTPeripheral
from registers import (
    CONTROL_REG,
    DATA_REG,
    INTC_IAR_REG,
    INTC_IER_REG,
    INTC_IPR_REG,
    INTC_PRIO_REG,
    INTERRUPT_REG,
    KBD_CTRL_FIFO_EN,
    KBD_CTRL_IRQ_EN,
    KBD_CTRL_POLL_MODE,
    KBD_STAT_CONNECTED,
    KBD_STAT_IRQ_PEND,
    KBD_STAT_OVERRUN,
    KBD_STAT_READY,
    MemoryMappedRegisters,
    STATUS_REG,
    TMR_CONTROL_REG,
    TMR_COUNT_REG,
    TMR_CTRL_AUTO_RELOAD,
    TMR_CTRL_ENABLE,
    TMR_CTRL_IRQ_EN,
    TMR_IRQ_REG,
    TMR_STAT_IRQ_PEND,
    TMR_STAT_RUNNING,
    TMR_STAT_TIMEOUT,
    TMR_STATUS_REG,
    UART_CONTROL_REG,
    UART_CTRL_ENABLE,
    UART_CTRL_IRQ_EN,
    UART_DATA_REG,
    UART_IRQ_REG,
    UART_STAT_IRQ_PEND,
    UART_STAT_OVERRUN,
    UART_STAT_RX_READY,
    UART_STAT_TX_EMPTY,
    UART_STATUS_REG,
)


@dataclass
class PipelineMicroOp:
    stage: str
    source: str
    value: Optional[int]
    label: str
    active_components: List[str]
    pulses: List[Dict[str, str]]
    addr_bus: int = 0
    data_bus: int = 0
    rw: str = "IDLE"


class PeripheralSimulation:
    """Full Hardware MMIO + Interrupt Simulation Engine."""

    def __init__(self) -> None:
        self.memory = MemoryMappedRegisters()
        self.cpu = CPU(self.memory)
        self.keyboard = KeyboardPeripheral()
        self.timer = TimerPeripheral(reload_value=4)
        self.uart = UARTPeripheral()
        self.interrupts = InterruptController()

        self.cycle: int = 0
        self.events: List[Dict[str, Any]] = []
        self.waveform: List[Dict[str, Any]] = []
        self.pipeline_queue: List[PipelineMicroOp] = []
        self.last_stage: Dict[str, Any] = {}
        self.latencies: List[int] = []
        self.last_key: str = "NONE"
        self.last_uart: str = "NONE"
        self.last_interrupt_status: str = "INACTIVE"
        self.polling_wasted_reads: int = 0
        self.polling_hits: int = 0
        self.step_mode: bool = False
        self.echo_to_uart: bool = False

        self.reset()

    def reset(self) -> None:
        self.memory.reset()
        self.cpu.reset()
        self.keyboard.reset()
        self.timer.reset()
        self.uart.reset()
        self.interrupts.reset()

        self.cycle = 0
        self.events.clear()
        self.waveform.clear()
        self.pipeline_queue.clear()
        self.latencies.clear()
        self.last_key = "NONE"
        self.last_uart = "NONE"
        self.last_interrupt_status = "INACTIVE"
        self.polling_wasted_reads = 0
        self.polling_hits = 0
        self.step_mode = False

        self._sync_status_registers()
        self.last_stage = {
            "stage": "IDLE",
            "label": "Hardware reset complete — ready for peripheral stimulus",
            "active_components": [],
            "pulses": [],
            "addr_bus": "0x00",
            "data_bus": "0x00",
            "rw": "IDLE",
        }
        self._record_waveform("IDLE", addr=0, data=0, rw="IDLE", inta=0)

    def _sync_status_registers(self) -> None:
        kbd_stat = KBD_STAT_CONNECTED if self.keyboard.connected else 0
        if self.keyboard.fifo:
            kbd_stat |= KBD_STAT_READY
        if self.keyboard.overrun_count > 0:
            kbd_stat |= KBD_STAT_OVERRUN
        if self.interrupts.pending_mask & (1 << 1):
            kbd_stat |= KBD_STAT_IRQ_PEND
        fifo_bits = min(7, len(self.keyboard.fifo)) << 5
        self.memory.write(STATUS_REG, (kbd_stat | fifo_bits) & 0xFF, master="KBD", record_bus=False)

        tmr_stat = TMR_STAT_RUNNING if self.timer.enabled else 0
        if self.interrupts.pending_mask & (1 << 0):
            tmr_stat |= TMR_STAT_TIMEOUT | TMR_STAT_IRQ_PEND
        self.memory.write(TMR_STATUS_REG, tmr_stat, master="TMR", record_bus=False)
        self.memory.write(TMR_COUNT_REG, self.timer.counter & 0xFF, master="TMR", record_bus=False)

        uart_stat = UART_STAT_TX_EMPTY
        if self.uart.rx_fifo:
            uart_stat |= UART_STAT_RX_READY
        if self.uart.overrun_count > 0:
            uart_stat |= UART_STAT_OVERRUN
        if self.interrupts.pending_mask & (1 << 2):
            uart_stat |= UART_STAT_IRQ_PEND
        self.memory.write(UART_STATUS_REG, uart_stat, master="UART", record_bus=False)

        ipr = self.interrupts.pending_mask & 0x07
        if ipr:
            ipr |= 0x80
        self.memory.write(INTC_IPR_REG, ipr, master="INTC", record_bus=False)

        ier = 0x80 if self.interrupts.interrupt_enabled else 0
        for idx in (0, 1, 2):
            if self.interrupts.channel_enabled.get(idx, True):
                ier |= (1 << idx)
        self.memory.write(INTC_IER_REG, ier, master="INTC", record_bus=False)

        if self.interrupts.active_irq is not None:
            vec = 0x20 + self.interrupts.active_irq
            self.memory.write(INTC_IAR_REG, vec | 0x80, master="INTC", record_bus=False)
        else:
            self.memory.write(INTC_IAR_REG, 0, master="INTC", record_bus=False)

        winner = self.interrupts.next_highest_pending()
        prio_val = ((min(15, self.interrupts.preemption_count) << 4)
                    | (0b100 | winner.irq_id if winner else 0))
        self.memory.write(INTC_PRIO_REG, prio_val & 0xFF, master="INTC", record_bus=False)

    def _log_event(self, category: str, message: str, detail: str = "") -> None:
        self.events.append(
            {
                "cycle": self.cycle,
                "category": category,
                "message": message,
                "detail": detail,
            }
        )
        if len(self.events) > 80:
            self.events = self.events[-80:]

    def _record_waveform(
        self,
        stage: str,
        addr: int,
        data: int,
        rw: str,
        inta: int = 0,
    ) -> None:
        mask = self.interrupts.pending_mask
        self.waveform.append(
            {
                "cycle": self.cycle,
                "stage": stage,
                "irq0": (mask >> 0) & 1,
                "irq1": (mask >> 1) & 1,
                "irq2": (mask >> 2) & 1,
                "inta": inta,
                "addr": f"{addr:#04x}",
                "data": f"{data:#04x}",
                "rw": rw,
                "cpu_state": self.cpu.state,
            }
        )
        if len(self.waveform) > 48:
            self.waveform = self.waveform[-48:]

    # ------------------------------------------------------------------
    # Control & Register Configuration
    # ------------------------------------------------------------------

    def set_mode(self, mode: str) -> None:
        mode = mode.upper()
        if mode not in ("INTERRUPT", "POLLING"):
            raise ValueError("Mode must be INTERRUPT or POLLING")
        self.cpu.mode = mode
        if mode == "POLLING":
            self.cpu.pc = 0x1004
            self.memory.set_bits(CONTROL_REG, KBD_CTRL_POLL_MODE, master="CPU", record_bus=True)
            self._log_event("MODE", "Switched CPU I/O Mode to POLLING", "PC=0x1004 busy-wait loop")
        else:
            self.cpu.pc = 0x1000
            self.memory.clear_bits(CONTROL_REG, KBD_CTRL_POLL_MODE, master="CPU", record_bus=True)
            self._log_event("MODE", "Switched CPU I/O Mode to INTERRUPT-DRIVEN", "PC=0x1000 WFI idle")

    def set_global_irq(self, enabled: bool) -> None:
        if enabled:
            self.interrupts.enable_interrupts(verbose=False)
            self.memory.set_bits(CONTROL_REG, KBD_CTRL_IRQ_EN, master="CPU", record_bus=True)
            self.cpu.psr |= 0x01
            self._log_event("INTC", "Global Interrupts ENABLED", "INTC_IER.GLOBAL_IE = 1")
        else:
            self.interrupts.disable_interrupts(verbose=False)
            self.memory.clear_bits(CONTROL_REG, KBD_CTRL_IRQ_EN, master="CPU", record_bus=True)
            self.cpu.psr &= ~0x01
            self._log_event("INTC", "Global Interrupts DISABLED", "INTC_IER.GLOBAL_IE = 0")
        self._sync_status_registers()

    def set_channel_irq(self, irq_id: int, enabled: bool) -> None:
        self.interrupts.set_channel_enable(irq_id, enabled)
        reg_map = {0: TMR_CONTROL_REG, 1: CONTROL_REG, 2: UART_CONTROL_REG}
        if irq_id in reg_map:
            if enabled:
                self.memory.set_bits(reg_map[irq_id], 0x02, master="CPU", record_bus=True)
            else:
                self.memory.clear_bits(reg_map[irq_id], 0x02, master="CPU", record_bus=True)
        self._sync_status_registers()
        self._log_event("INTC", f"IRQ{irq_id} {'ENABLED' if enabled else 'MASKED'}")

    def set_keyboard_connected(self, connected: bool) -> None:
        self.keyboard.connected = connected
        self._sync_status_registers()
        self._log_event("PERIPHERAL", f"Keyboard {'CONNECTED' if connected else 'DISCONNECTED'}")

    def set_wait_states(self, ws: int) -> None:
        self.cpu.wait_states = max(0, min(3, int(ws)))
        self._log_event("BUS", f"APB Bus Wait-States set to {self.cpu.wait_states} cycles")

    def cpu_write_mmio(self, address: int, value: int) -> None:
        self.cycle += 1
        self.memory.set_cycle(self.cycle)
        self.cpu.write_register(address, value, verbose=False)

        if address == CONTROL_REG:
            self.keyboard.fifo_enabled = bool(value & KBD_CTRL_FIFO_EN)
            if value & 0x10:
                self.keyboard.overrun_count = 0
                self.keyboard.fifo.clear()
                self.memory.clear_bits(CONTROL_REG, 0x10, master="HW", record_bus=False)
            self.cpu.mode = "POLLING" if (value & KBD_CTRL_POLL_MODE) else "INTERRUPT"
            self.interrupts.set_channel_enable(1, bool(value & KBD_CTRL_IRQ_EN))
        elif address == TMR_CONTROL_REG:
            self.timer.enabled = bool(value & TMR_CTRL_ENABLE)
            self.timer.auto_reload = bool(value & TMR_CTRL_AUTO_RELOAD)
            self.interrupts.set_channel_enable(0, bool(value & TMR_CTRL_IRQ_EN))
        elif address == TMR_COUNT_REG:
            self.timer.set_reload(max(1, value))
        elif address == UART_CONTROL_REG:
            self.uart.enabled = bool(value & UART_CTRL_ENABLE)
            self.interrupts.set_channel_enable(2, bool(value & UART_CTRL_IRQ_EN))
        elif address == INTC_IER_REG:
            self.interrupts.interrupt_enabled = bool(value & 0x80)
            for idx in (0, 1, 2):
                self.interrupts.set_channel_enable(idx, bool(value & (1 << idx)))

        self._sync_status_registers()
        self.last_stage = {
            "stage": "MMIO_WRITE",
            "label": f"CPU wrote {value:#04x} -> {address:#04x}",
            "active_components": ["CPU", "REGISTER_BANK"],
            "pulses": [{"from": "CPU", "to": "REGISTER_BANK", "bus": "DATA"}],
            "addr_bus": f"{address:#04x}",
            "data_bus": f"{value:#04x}",
            "rw": "WRITE",
        }
        self._record_waveform("MMIO_WRITE", addr=address, data=value, rw="WR")
        self._log_event("MMIO", f"CPU WRITE {value:#04x} -> {address:#04x}")

    def cpu_read_mmio(self, address: int) -> int:
        self.cycle += 1
        self.memory.set_cycle(self.cycle)
        val = self.cpu.read_register(address, verbose=False)
        self.last_stage = {
            "stage": "MMIO_READ",
            "label": f"CPU read {address:#04x} -> {val:#04x}",
            "active_components": ["CPU", "REGISTER_BANK"],
            "pulses": [
                {"from": "CPU", "to": "REGISTER_BANK", "bus": "ADDR"},
                {"from": "REGISTER_BANK", "to": "CPU", "bus": "DATA"},
            ],
            "addr_bus": f"{address:#04x}",
            "data_bus": f"{val:#04x}",
            "rw": "READ",
        }
        self._record_waveform("MMIO_READ", addr=address, data=val, rw="RD")
        self._log_event("MMIO", f"CPU READ {address:#04x} -> {val:#04x}")
        return val

    # ------------------------------------------------------------------
    # Event Enqueueing & Pipeline Execution
    # ------------------------------------------------------------------

    def _build_event_ops(self, source: str, data: int, label: str) -> List[PipelineMicroOp]:
        ch = CHANNELS[source]
        data_addr = {"Timer": TMR_COUNT_REG, "Keyboard": DATA_REG, "UART": UART_DATA_REG}[source]
        irq_addr = {"Timer": TMR_IRQ_REG, "Keyboard": INTERRUPT_REG, "UART": UART_IRQ_REG}[source]
        periph_node = {"Timer": "TIMER", "Keyboard": "KEYBOARD", "UART": "UART"}[source]

        ops: List[PipelineMicroOp] = [
            PipelineMicroOp(
                stage="T1_PERIPHERAL_LATCH",
                source=source,
                value=data,
                label=f"{source} latched {label} ({data:#04x}) into MMIO Register",
                active_components=[periph_node, "REGISTER_BANK"],
                pulses=[{"from": periph_node, "to": "REGISTER_BANK", "bus": "DATA"}],
                addr_bus=data_addr,
                data_bus=data,
                rw="HW_WR",
            )
        ]

        if self.cpu.mode == "INTERRUPT":
            ops.append(
                PipelineMicroOp(
                    stage="T2_IRQ_ASSERT",
                    source=source,
                    value=data,
                    label=f"{source} asserts IRQ{ch.irq_id} (Vector {ch.vector:#04x})",
                    active_components=[periph_node, "INTC", "REGISTER_BANK"],
                    pulses=[{"from": periph_node, "to": "INTC", "bus": "IRQ"}],
                    addr_bus=irq_addr,
                    data_bus=ch.vector,
                    rw="IRQ",
                )
            )
            ops.append(
                PipelineMicroOp(
                    stage="T3_CPU_IRQ_ACK",
                    source=source,
                    value=data,
                    label=f"INTC arbitrates IRQ{ch.irq_id} -> CPU saves context & sends INTA",
                    active_components=["INTC", "CPU"],
                    pulses=[{"from": "INTC", "to": "CPU", "bus": "IRQ"}],
                    addr_bus=INTC_IAR_REG,
                    data_bus=ch.vector,
                    rw="INTA",
                )
            )
            ops.append(
                PipelineMicroOp(
                    stage="T4_MMIO_READ",
                    source=source,
                    value=data,
                    label=f"ISR reads {source} DATA_REG ({data_addr:#04x}) -> R0 = {data:#04x}",
                    active_components=["CPU", "REGISTER_BANK"],
                    pulses=[
                        {"from": "CPU", "to": "REGISTER_BANK", "bus": "ADDR"},
                        {"from": "REGISTER_BANK", "to": "CPU", "bus": "DATA"},
                    ],
                    addr_bus=data_addr,
                    data_bus=data,
                    rw="RD",
                )
            )
            if source == "Keyboard" and self.echo_to_uart:
                ops.append(
                    PipelineMicroOp(
                        stage="T4_UART_ECHO",
                        source=source,
                        value=data,
                        label=f"ISR echoes R0 ({data:#04x}) -> UART_DATA_REG (0x20) TX",
                        active_components=["CPU", "REGISTER_BANK", "UART"],
                        pulses=[
                            {"from": "CPU", "to": "REGISTER_BANK", "bus": "DATA"},
                            {"from": "REGISTER_BANK", "to": "UART", "bus": "DATA"},
                        ],
                        addr_bus=UART_DATA_REG,
                        data_bus=data,
                        rw="TX_WR",
                    )
                )
            ops.append(
                PipelineMicroOp(
                    stage="T5_EOI_CLEAR",
                    source=source,
                    value=data,
                    label=f"ISR clears STATUS & writes EOI -> IRET restores context",
                    active_components=["CPU", "REGISTER_BANK", "INTC"],
                    pulses=[
                        {"from": "CPU", "to": "REGISTER_BANK", "bus": "CTRL"},
                        {"from": "CPU", "to": "INTC", "bus": "CTRL"},
                    ],
                    addr_bus=INTC_IAR_REG,
                    data_bus=0x00,
                    rw="EOI",
                )
            )
        else:
            stat_addr = STATUS_REG if source == "Keyboard" else (TMR_STATUS_REG if source == "Timer" else UART_STATUS_REG)
            for poll_idx in range(1, 4):
                ops.append(
                    PipelineMicroOp(
                        stage="T2_POLL_SPIN",
                        source=source,
                        value=data,
                        label=f"Polling Loop #{poll_idx}: CPU checks STATUS_REG ({stat_addr:#04x})",
                        active_components=["CPU", "REGISTER_BANK"],
                        pulses=[{"from": "CPU", "to": "REGISTER_BANK", "bus": "ADDR"}],
                        addr_bus=stat_addr,
                        data_bus=0x01 if poll_idx == 3 else 0x00,
                        rw="POLL",
                    )
                )
            ops.append(
                PipelineMicroOp(
                    stage="T4_MMIO_READ",
                    source=source,
                    value=data,
                    label=f"Poll Hit! CPU reads {source} DATA_REG ({data_addr:#04x}) -> R0 = {data:#04x}",
                    active_components=["CPU", "REGISTER_BANK"],
                    pulses=[
                        {"from": "CPU", "to": "REGISTER_BANK", "bus": "ADDR"},
                        {"from": "REGISTER_BANK", "to": "CPU", "bus": "DATA"},
                    ],
                    addr_bus=data_addr,
                    data_bus=data,
                    rw="RD",
                )
            )
            ops.append(
                PipelineMicroOp(
                    stage="T5_POLL_CLEAR",
                    source=source,
                    value=data,
                    label=f"CPU clears STATUS_REG and resumes polling loop",
                    active_components=["CPU", "REGISTER_BANK"],
                    pulses=[{"from": "CPU", "to": "REGISTER_BANK", "bus": "CTRL"}],
                    addr_bus=stat_addr,
                    data_bus=0x00,
                    rw="WR",
                )
            )
        return ops

    def _enqueue_peripheral_pipeline(self, source: str, data: int, label: str, preempt: bool = False) -> None:
        ops = self._build_event_ops(source, data, label)
        if preempt and self.pipeline_queue:
            # Preempt active lower-priority ISR by inserting higher-priority ops at the front
            self.pipeline_queue = ops + self.pipeline_queue
        else:
            self.pipeline_queue.extend(ops)

    def _isr_addr_for(self, source: str, offset: int) -> int:
        base = {"Timer": 0x2000, "Keyboard": 0x2040, "UART": 0x2080}[source]
        return base + offset

    def execute_micro_op(self) -> Optional[Dict[str, Any]]:
        if not self.pipeline_queue:
            return None

        op = self.pipeline_queue.pop(0)
        ws_penalty = self.cpu.wait_states if op.stage in ("T4_MMIO_READ", "T4_UART_ECHO", "T2_POLL_SPIN") else 0
        self.cycle += 1 + ws_penalty
        self.cpu.total_cycles += 1 + ws_penalty
        self.cpu.wait_cycles += ws_penalty
        self.memory.set_cycle(self.cycle)
        inta_signal = 0

        if op.stage == "T1_PERIPHERAL_LATCH":
            if op.source == "Keyboard" and op.value is not None:
                self.memory.write(DATA_REG, op.value, master="KBD", record_bus=True)
            elif op.source == "UART" and op.value is not None:
                self.memory.write(UART_DATA_REG, op.value, master="UART", record_bus=True)
            elif op.source == "Timer" and op.value is not None:
                self.memory.write(TMR_COUNT_REG, op.value, master="TMR", record_bus=True)
            self.cpu.state = "PERIPH_RDY"
            self.cpu.useful_cycles += 1
            self._log_event("PERIPHERAL", op.label)

        elif op.stage == "T2_IRQ_ASSERT":
            granted = self.interrupts.request_interrupt(op.source, verbose=False)
            irq_reg = {"Timer": TMR_IRQ_REG, "Keyboard": INTERRUPT_REG, "UART": UART_IRQ_REG}[op.source]
            vec = CHANNELS[op.source].vector
            if granted:
                self.memory.write(irq_reg, (vec & 0xF0) | 0x01, master="INTC", record_bus=True)
                self.last_interrupt_status = "PENDING"
                self.cpu.state = "IRQ_PENDING"
                self._log_event("IRQ", op.label, f"INTC_IPR = {self.interrupts.pending_mask:#04x}")
            else:
                self.memory.write(irq_reg, 0x04, master="INTC", record_bus=True)
                self.last_interrupt_status = "MASKED"
                self.cpu.state = "IDLE"
                self._log_event("MASKED", f"{op.source} IRQ masked by Interrupt Controller")
                while self.pipeline_queue and self.pipeline_queue[0].stage != "T1_PERIPHERAL_LATCH":
                    self.pipeline_queue.pop(0)
                op = PipelineMicroOp(
                    stage="T2_IRQ_MASKED",
                    source=op.source,
                    value=op.value,
                    label=f"IRQ masked! CPU remains IDLE; data stays buffered in {op.source} FIFO",
                    active_components=["INTC", "REGISTER_BANK"],
                    pulses=[{"from": "INTC", "to": "REGISTER_BANK", "bus": "CTRL"}],
                    addr_bus=irq_reg,
                    data_bus=0x04,
                    rw="MASK",
                )

        elif op.stage == "T3_CPU_IRQ_ACK":
            ch = self.interrupts.acknowledge_interrupt()
            if ch:
                self.cpu.save_context(ch.vector, name=ch.name, priority=ch.priority)
                self.cpu.isr_cycles += 1
                self.latencies.append(2 + self.cpu.wait_states)
                inta_signal = 1
                self.last_interrupt_status = f"SERVICING IRQ{ch.irq_id}"
                self._log_event("CPU_ACK", op.label, f"PC={self.cpu.pc:#06x} SP={self.cpu.sp:#06x}")

        elif op.stage == "T2_POLL_SPIN":
            self.cpu.state = "POLLING"
            self.cpu.pc = 0x1004
            self.cpu.polling_cycles += 1 + ws_penalty
            self.polling_wasted_reads += 1
            self.memory.read(op.addr_bus, master="CPU", record_bus=True)
            self._log_event("POLL", op.label)

        elif op.stage == "T4_MMIO_READ":
            self.cpu.state = "MMIO_READ"
            if self.cpu.mode == "INTERRUPT":
                self.cpu.pc = self._isr_addr_for(op.source, 4)
                self.cpu.isr_cycles += 1 + ws_penalty
            else:
                self.cpu.pc = 0x1008
                self.cpu.useful_cycles += 1
                self.polling_hits += 1
                self.latencies.append(4 + ws_penalty)
            val = self.cpu.read_register(op.addr_bus, verbose=False)
            if op.source == "Keyboard":
                self.keyboard.pop_data()
                nxt = self.keyboard.peek_data()
                if nxt is not None:
                    self.memory.write(DATA_REG, nxt, master="KBD", record_bus=False)
            elif op.source == "UART":
                self.uart.pop_rx()
            self._log_event("CPU_READ", f"CPU read {op.addr_bus:#04x} -> {val:#04x}" + (f" ('{chr(val)}')" if 32 <= val <= 126 else ""))

        elif op.stage == "T4_UART_ECHO":
            self.cpu.state = "ISR_EXEC"
            self.cpu.pc = 0x2048
            self.cpu.isr_cycles += 1 + ws_penalty
            if op.value is not None:
                self.cpu.write_register(UART_DATA_REG, op.value, verbose=False)
                self.uart.tx_history.append(chr(op.value) if 32 <= op.value <= 126 else f"{op.value:#04x}")
                self.last_uart = chr(op.value) if 32 <= op.value <= 126 else f"{op.value:#04x}"
            self._log_event("UART_TX", op.label)

        elif op.stage in ("T5_EOI_CLEAR", "T5_POLL_CLEAR"):
            if op.stage == "T5_EOI_CLEAR":
                ch = self.interrupts.complete_interrupt()
                self.cpu.restore_context()
                self.cpu.isr_cycles += 1
                if ch:
                    irq_reg = {"Timer": TMR_IRQ_REG, "Keyboard": INTERRUPT_REG, "UART": UART_IRQ_REG}[ch.name]
                    self.memory.write(irq_reg, 0x02, master="CPU", record_bus=True)
                self.last_interrupt_status = "HANDLED" if self.interrupts.active_irq is None else f"RESUMED IRQ{self.interrupts.active_irq}"
            else:
                self.cpu.state = "IDLE"
                self.cpu.pc = 0x1004
                self.last_interrupt_status = "POLLED"
            self._log_event("EOI", op.label)

        self._sync_status_registers()
        self.last_stage = {
            "stage": op.stage,
            "label": op.label,
            "active_components": op.active_components,
            "pulses": op.pulses,
            "addr_bus": f"{op.addr_bus:#04x}",
            "data_bus": f"{op.data_bus:#04x}",
            "rw": op.rw,
        }
        self._record_waveform(op.stage, addr=op.addr_bus, data=op.data_bus, rw=op.rw, inta=inta_signal)
        return self.last_stage

    def step_cycle(self) -> Dict[str, Any]:
        if self.pipeline_queue:
            self.execute_micro_op()
            return self.snapshot()

        self.cycle += 1
        self.cpu.total_cycles += 1
        self.memory.set_cycle(self.cycle)

        if self.cpu.mode == "POLLING":
            self.cpu.state = "POLLING"
            self.cpu.pc = 0x1004
            self.cpu.polling_cycles += 1
            self.polling_wasted_reads += 1
            status_val = self.cpu.read_register(STATUS_REG, verbose=False)
            self.last_stage = {
                "stage": "IDLE_POLL",
                "label": f"Polling cycle: CPU reads STATUS_REG ({status_val:#04x}) — no new data",
                "active_components": ["CPU", "REGISTER_BANK"],
                "pulses": [{"from": "CPU", "to": "REGISTER_BANK", "bus": "ADDR"}],
                "addr_bus": f"{STATUS_REG:#04x}",
                "data_bus": f"{status_val:#04x}",
                "rw": "POLL",
            }
            self._record_waveform("IDLE_POLL", addr=STATUS_REG, data=status_val, rw="POLL")
            self._log_event("POLL", "CPU wasted 1 polling cycle checking STATUS_REG = 0x00")
        else:
            self.cpu.state = "IDLE"
            self.cpu.pc = 0x1000
            self.cpu.idle_cycles += 1
            self.last_stage = {
                "stage": "IDLE",
                "label": "CPU in low-power WFI (Wait For Interrupt) state",
                "active_components": [],
                "pulses": [],
                "addr_bus": "0x00",
                "data_bus": "0x00",
                "rw": "IDLE",
            }
            self._record_waveform("IDLE", addr=0, data=0, rw="IDLE")
        return self.snapshot()

    def drain_pipeline(self) -> List[Dict[str, Any]]:
        frames: List[Dict[str, Any]] = []
        while self.pipeline_queue:
            frame = self.execute_micro_op()
            if frame:
                frames.append(frame)
        return frames

    def process_key(self, key: str, step_only: bool = False, verbose: bool = False) -> Optional[int]:
        code = self.keyboard.press_key(key, verbose=verbose)
        if code is None:
            self._log_event("ERROR", f"Keyboard rejected key '{key}' (disconnected or invalid)")
            self._sync_status_registers()
            return None

        self.last_key = key
        preempt = self.interrupts.active_irq is not None and CHANNELS["Keyboard"].priority < self.interrupts.active_irq
        self._enqueue_peripheral_pipeline("Keyboard", code, f"'{key}'", preempt=preempt)
        if not step_only and not self.step_mode:
            self.drain_pipeline()
        else:
            self.execute_micro_op()
        return code

    def trigger_timer(self, force_timeout: bool = True, step_only: bool = False) -> bool:
        if force_timeout:
            self.timer.counter = 1
        expired = self.timer.tick()
        self._sync_status_registers()
        if expired:
            val = self.timer.timeout_count & 0xFF
            preempt = self.interrupts.active_irq is not None
            self._enqueue_peripheral_pipeline("Timer", val, f"Tick#{self.timer.timeout_count}", preempt=preempt)
            if not step_only and not self.step_mode:
                self.drain_pipeline()
            else:
                self.execute_micro_op()
        else:
            self.cycle += 1
            self.memory.set_cycle(self.cycle)
            self._log_event("TIMER", f"Timer decremented -> counter={self.timer.counter}")
        return expired

    def send_uart(self, text: str, step_only: bool = False) -> int:
        if not text:
            return 0
        count = 0
        for ch in text[:8]:
            code = ord(ch) & 0xFF
            if self.uart.receive_byte(code):
                self.last_uart = ch
                self._enqueue_peripheral_pipeline("UART", code, f"UART '{ch}'")
                count += 1
        if not step_only and not self.step_mode:
            self.drain_pipeline()
        elif self.pipeline_queue:
            self.execute_micro_op()
        return count

    # ------------------------------------------------------------------
    # Curated Hardware Scenarios & Benchmarks
    # ------------------------------------------------------------------

    def run_scenario(self, scenario_id: str) -> Dict[str, Any]:
        self.reset()

        if scenario_id == "single_key":
            self.process_key("A")
            return {"title": "TC-01: Single Key Interrupt Flow", "summary": "Key 'A' (0x41) triggered IRQ1, serviced via Vector 0x21."}

        if scenario_id == "masked_irq":
            self.set_global_irq(False)
            self.process_key("X")
            return {"title": "TC-02: Masked Interrupt Suppression", "summary": "Global IE=0 suppressed IRQ1; key 'X' remained buffered in RX FIFO."}

        if scenario_id == "polling_vs_interrupt":
            self.set_mode("POLLING")
            for _ in range(8):
                self.step_cycle()
            for ch in ("P", "O", "L"):
                self.process_key(ch)
            poll_cycles = self.cpu.polling_cycles
            poll_reads = self.memory.read_count

            self.reset()
            self.set_mode("INTERRUPT")
            for _ in range(8):
                self.step_cycle()
            for ch in ("I", "R", "Q"):
                self.process_key(ch)
            self._log_event(
                "BENCHMARK",
                f"Interrupt-Driven saved {poll_cycles - self.cpu.isr_cycles} overhead cycles vs Polling",
                f"Polling reads={poll_reads} vs Interrupt reads={self.memory.read_count}",
            )
            return {
                "title": "TC-03: Polling vs Interrupt-Driven Benchmark",
                "summary": f"Interrupt mode avoided {poll_cycles} wasted polling cycles across 8 idle ticks + 3 events.",
            }

        if scenario_id == "priority_arbitration":
            self.interrupts.request_interrupt("UART", verbose=False)
            self.interrupts.request_interrupt("Keyboard", verbose=False)
            self.interrupts.request_interrupt("Timer", verbose=False)
            self.memory.write(DATA_REG, ord("K"), master="KBD", record_bus=True)
            self.memory.write(UART_DATA_REG, ord("U"), master="UART", record_bus=True)
            self.memory.write(TMR_COUNT_REG, 1, master="TMR", record_bus=True)
            order = []
            while True:
                ch = self.interrupts.acknowledge_interrupt()
                if not ch:
                    break
                order.append(f"IRQ{ch.irq_id}:{ch.name}")
                self.cpu.save_context(ch.vector, name=ch.name, priority=ch.priority)
                self.cycle += 1
                self.cpu.total_cycles += 1
                self.cpu.isr_cycles += 1
                self.interrupts.complete_interrupt()
                self.cpu.restore_context()
            self._sync_status_registers()
            self._log_event("ARBITRATION", f"Serviced priority order: {' -> '.join(order)}")
            return {
                "title": "TC-04: Multi-Peripheral Priority Arbitration",
                "summary": f"Simultaneous Timer+Keyboard+UART resolved strictly as: {' > '.join(order)}",
            }

        if scenario_id == "fifo_overrun":
            self.set_global_irq(False)
            for idx in range(18):
                self.keyboard.press_key(chr(65 + (idx % 26)), verbose=False)
            self._sync_status_registers()
            self._log_event(
                "OVERRUN",
                f"18 keys arrived while masked -> FIFO full (16/16), Overruns={self.keyboard.overrun_count}",
                "STATUS_REG.OVERRUN (bit 3) asserted!",
            )
            return {
                "title": "TC-05: FIFO Buffer Saturation & Overrun Flag",
                "summary": f"Injected 18 rapid keys with CPU masked; 16 buffered and {self.keyboard.overrun_count} overrun flagged in STATUS_REG.",
            }

        if scenario_id == "nested_preemption":
            # Enter UART (IRQ2) ISR, pause mid-ISR, then preempt with Timer (IRQ0)
            self.step_mode = True
            self.send_uart("U", step_only=True)  # T1
            self.step_cycle()  # T2 IRQ2 Assert
            self.step_cycle()  # T3 CPU Ack IRQ2 (inside ISR_UART)
            self.trigger_timer(force_timeout=True, step_only=True)  # Preempts ahead of UART T4/T5!
            self.step_cycle()  # T2 IRQ0 Assert
            self.step_cycle()  # T3 CPU Ack IRQ0 -> Call stack depth = 2!
            return {
                "title": "TC-06: Nested ISR Preemption (IRQ0 preempts IRQ2)",
                "summary": "Timer IRQ0 preempted active UART IRQ2 mid-ISR! Inspect Call Stack (depth=2) & click Step Clock to unwind.",
            }

        if scenario_id == "step_pipeline":
            self.step_mode = True
            self.process_key("Z", step_only=True)
            return {
                "title": "TC-07: Cycle-Stepped Hardware Pipeline",
                "summary": "Key 'Z' staged at T1_PERIPHERAL_LATCH. Click 'Step Clock' to watch T2->T5 execute cycle by cycle.",
            }

        raise ValueError(f"Unknown scenario: {scenario_id}")

    def metrics(self) -> Dict[str, Any]:
        total = max(1, self.cpu.total_cycles)
        overhead = self.cpu.polling_cycles
        efficiency = round(max(0.0, 100.0 * (1.0 - (overhead / total))), 1)
        avg_latency = round(sum(self.latencies) / len(self.latencies), 2) if self.latencies else 0.0
        return {
            "total_cycles": self.cpu.total_cycles,
            "useful_cycles": self.cpu.useful_cycles,
            "isr_cycles": self.cpu.isr_cycles,
            "polling_cycles": self.cpu.polling_cycles,
            "idle_cycles": self.cpu.idle_cycles,
            "wait_cycles": self.cpu.wait_cycles,
            "cpu_efficiency_pct": efficiency,
            "avg_latency_cycles": avg_latency,
            "bus_reads": self.memory.read_count,
            "bus_writes": self.memory.write_count,
            "total_bus_ops": self.memory.read_count + self.memory.write_count,
            "interrupts_total": self.interrupts.interrupt_count,
            "interrupts_masked": self.interrupts.masked_count,
            "preemptions": self.interrupts.preemption_count,
            "kbd_events": self.keyboard.event_count,
            "kbd_fifo_depth": len(self.keyboard.fifo),
            "kbd_fifo_capacity": self.keyboard.fifo_capacity,
            "kbd_overruns": self.keyboard.overrun_count,
            "timer_timeouts": self.timer.timeout_count,
            "uart_rx_count": self.uart.rx_count,
        }

    def snapshot(self) -> Dict[str, Any]:
        self._sync_status_registers()
        return {
            "cycle": self.cycle,
            "step_mode": self.step_mode,
            "echo_to_uart": self.echo_to_uart,
            "pending_micro_ops": len(self.pipeline_queue),
            "last_key": self.last_key,
            "last_uart": self.last_uart,
            "last_interrupt_status": self.last_interrupt_status,
            "last_stage": self.last_stage,
            "cpu": self.cpu.snapshot(),
            "interrupts": self.interrupts.snapshot(),
            "peripherals": {
                "keyboard": {
                    "connected": self.keyboard.connected,
                    "last_key": self.keyboard.last_key,
                    "last_ascii": self.keyboard.last_ascii,
                    "event_count": self.keyboard.event_count,
                    "fifo": [chr(c) if 32 <= c <= 126 else f"{c:#04x}" for c in self.keyboard.fifo],
                    "fifo_depth": len(self.keyboard.fifo),
                    "fifo_capacity": self.keyboard.fifo_capacity,
                    "overrun_count": self.keyboard.overrun_count,
                    "fifo_enabled": self.keyboard.fifo_enabled,
                },
                "timer": {
                    "enabled": self.timer.enabled,
                    "auto_reload": self.timer.auto_reload,
                    "counter": self.timer.counter,
                    "reload_value": self.timer.reload_value,
                    "timeout_count": self.timer.timeout_count,
                },
                "uart": {
                    "enabled": self.uart.enabled,
                    "baud_rate": self.uart.baud_rate,
                    "rx_count": self.uart.rx_count,
                    "rx_depth": len(self.uart.rx_fifo),
                    "tx_history": list(self.uart.tx_history[-16:]),
                    "overrun_count": self.uart.overrun_count,
                },
            },
            "registers": self.memory.snapshot(),
            "bus_log": [
                {
                    "cycle": tx.cycle,
                    "master": tx.master,
                    "op": tx.op,
                    "address": f"{tx.address:#04x}",
                    "register": tx.register_name,
                    "value": f"{tx.value:#04x}",
                    "decimal": tx.value,
                    "binary": f"{tx.value:08b}",
                }
                for tx in reversed(self.memory.bus_log[-30:])
            ],
            "events": list(reversed(self.events[-30:])),
            "waveform": self.waveform[-32:],
            "metrics": self.metrics(),
        }


if __name__ == "__main__":
    simulator = PeripheralSimulation()
    print("MEMORY-MAPPED PERIPHERAL SIMULATOR (CLI MODE)")
    print("Type a character to generate an interrupt, or 'exit' to stop.")
    while True:
        key = input("\nEnter a key: ")
        if key.lower() == "exit":
            print("Simulation stopped.")
            break
        if len(key) == 1:
            simulator.process_key(key, verbose=True)
            simulator.memory.display_registers()
        else:
            print("Please enter exactly one character.")
