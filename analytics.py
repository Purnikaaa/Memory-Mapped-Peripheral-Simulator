"""Performance Benchmark & Automated Verification Suite Runner.

Provides:
  - Controlled Interrupt-Driven (0WS & 2WS) vs Polling I/O comparative benchmark
  - Automated 10-case Test Suite (TC-01..TC-10) with Expected vs Actual results
"""

from __future__ import annotations

from typing import Any, Dict, List

from registers import (
    DATA_REG,
    INTERRUPT_REG,
    KBD_STAT_OVERRUN,
    STATUS_REG,
    TMR_COUNT_REG,
    UART_DATA_REG,
)
from simulation import PeripheralSimulation


def _run_workload(mode: str, wait_states: int, idle_ticks: int, event_count: int) -> Dict[str, Any]:
    sim = PeripheralSimulation()
    sim.set_mode(mode)
    sim.set_wait_states(wait_states)
    for i in range(idle_ticks):
        sim.step_cycle()
        if i % max(1, idle_ticks // event_count) == 0 and sim.keyboard.event_count < event_count:
            sim.process_key(chr(65 + sim.keyboard.event_count))
    while sim.keyboard.event_count < event_count:
        sim.process_key(chr(65 + sim.keyboard.event_count))
    return sim.metrics()


def run_comparative_benchmark(idle_ticks: int = 25, event_count: int = 5) -> Dict[str, Any]:
    """Compare Polling I/O vs Interrupt-Driven I/O (0WS and 2WS APB bus)."""
    poll_metrics = _run_workload("POLLING", 0, idle_ticks, event_count)
    irq_metrics = _run_workload("INTERRUPT", 0, idle_ticks, event_count)
    irq_ws2_metrics = _run_workload("INTERRUPT", 2, idle_ticks, event_count)

    return {
        "workload": f"{idle_ticks} clock cycles + {event_count} peripheral events",
        "polling": poll_metrics,
        "interrupt": irq_metrics,
        "interrupt_ws2": irq_ws2_metrics,
        "speedup_bus_reads": round(
            poll_metrics["bus_reads"] / max(1, irq_metrics["bus_reads"]), 2
        ),
        "saved_polling_cycles": poll_metrics["polling_cycles"],
    }


def run_verification_suite() -> Dict[str, Any]:
    """Execute 10 deterministic hardware verification test cases."""
    cases: List[Dict[str, Any]] = []

    def add_case(tc_id: str, title: str, expected: str, actual: str, passed: bool) -> None:
        cases.append(
            {
                "id": tc_id,
                "title": title,
                "expected": expected,
                "actual": actual,
                "passed": bool(passed),
            }
        )

    # TC-01: Register Map Read/Write & Bounds Checking
    sim = PeripheralSimulation()
    sim.cpu_write_mmio(DATA_REG, 0x41)
    read_val = sim.cpu_read_mmio(DATA_REG)
    bounds_blocked = False
    try:
        sim.memory.write(DATA_REG, 300)
    except ValueError:
        bounds_blocked = True
    add_case(
        "TC-01",
        "Register Map Read/Write & 8-bit Bounds Check",
        "Write 0x41 -> Read 0x41; out-of-range (300) raises ValueError",
        f"Read={read_val:#04x}, BoundsBlocked={bounds_blocked}",
        read_val == 0x41 and bounds_blocked,
    )

    # TC-02: Keyboard Event -> DATA_REG -> IRQ1 -> CPU R0
    sim.reset()
    sim.process_key("K")
    r0_val = sim.cpu.r0
    irq_cnt = sim.interrupts.interrupt_count
    add_case(
        "TC-02",
        "Keyboard Interrupt End-to-End Flow",
        "Key 'K' -> ASCII 0x4b in R0, 1 IRQ handled, STATUS cleared",
        f"R0={r0_val:#04x}, IRQs={irq_cnt}, STATUS={sim.memory.read(STATUS_REG, record_bus=False):#04x}",
        r0_val == ord("K") and irq_cnt == 1 and sim.memory.read(INTERRUPT_REG, record_bus=False) == 0x02,
    )

    # TC-03: Global Interrupt Masking Suppression
    sim.reset()
    sim.set_global_irq(False)
    sim.process_key("M")
    masked = sim.interrupts.masked_count
    fifo_depth = len(sim.keyboard.fifo)
    add_case(
        "TC-03",
        "Global Interrupt Masking (IE=0)",
        "IRQ masked (masked=1, handled=0), key buffered in FIFO (depth=1)",
        f"Masked={masked}, Handled={sim.interrupts.handled_counts['Keyboard']}, FIFO={fifo_depth}",
        masked == 1 and sim.interrupts.handled_counts["Keyboard"] == 0 and fifo_depth == 1,
    )

    # TC-04: Disconnected Peripheral Fault Handling
    sim.reset()
    sim.set_keyboard_connected(False)
    res = sim.process_key("Z")
    add_case(
        "TC-04",
        "Disconnected Peripheral Rejection",
        "Key press returns None, 0 interrupts generated",
        f"Result={res}, IRQs={sim.interrupts.interrupt_count}",
        res is None and sim.interrupts.interrupt_count == 0,
    )

    # TC-05: Priority Arbitration (Timer IRQ0 > Keyboard IRQ1 > UART IRQ2)
    sim.reset()
    sim.interrupts.request_interrupt("UART", verbose=False)
    sim.interrupts.request_interrupt("Keyboard", verbose=False)
    sim.interrupts.request_interrupt("Timer", verbose=False)
    order = []
    while True:
        ch = sim.interrupts.acknowledge_interrupt()
        if not ch:
            break
        order.append(ch.name)
        sim.interrupts.complete_interrupt()
    add_case(
        "TC-05",
        "NVIC Priority Arbitration (IRQ0 > IRQ1 > IRQ2)",
        "Order: ['Timer', 'Keyboard', 'UART']",
        f"Order: {order}",
        order == ["Timer", "Keyboard", "UART"],
    )

    # TC-06: FIFO Saturation & Overrun Detection
    sim.reset()
    sim.set_global_irq(False)
    for i in range(18):
        sim.keyboard.press_key(chr(65 + (i % 26)), verbose=False)
    sim._sync_status_registers()
    stat = sim.memory.read(STATUS_REG, record_bus=False)
    overrun_bit = bool(stat & KBD_STAT_OVERRUN)
    add_case(
        "TC-06",
        "16-Byte RX FIFO Overrun Detection",
        "18 rapid keys -> 16 buffered, 2 overruns, STATUS_REG.OVERRUN=1",
        f"FIFO={len(sim.keyboard.fifo)}/16, Overruns={sim.keyboard.overrun_count}, Bit3={overrun_bit}",
        len(sim.keyboard.fifo) == 16 and sim.keyboard.overrun_count == 2 and overrun_bit,
    )

    # TC-07: Polling vs Interrupt-Driven Efficiency
    bench = run_comparative_benchmark(idle_ticks=20, event_count=4)
    add_case(
        "TC-07",
        "Interrupt-Driven vs Polling Efficiency Benchmark",
        "Interrupt mode achieves higher CPU efficiency & fewer bus reads",
        f"IRQ Eff={bench['interrupt']['cpu_efficiency_pct']}% vs Poll Eff={bench['polling']['cpu_efficiency_pct']}%",
        bench["interrupt"]["cpu_efficiency_pct"] > bench["polling"]["cpu_efficiency_pct"]
        and bench["interrupt"]["bus_reads"] < bench["polling"]["bus_reads"],
    )

    # TC-08: Programmable Timer Auto-Reload & UART RX Interrupt
    sim.reset()
    sim.trigger_timer(force_timeout=True)
    sim.send_uart("OK")
    add_case(
        "TC-08",
        "Multi-Peripheral Timer & UART Interrupts",
        "Timer IRQ0=1, UART IRQ2=2 handled cleanly",
        f"Handled={sim.interrupts.handled_counts}",
        sim.interrupts.handled_counts["Timer"] == 1
        and sim.interrupts.handled_counts["UART"] == 2
        and sim.memory.read(TMR_COUNT_REG, record_bus=False) == sim.timer.reload_value,
    )

    # TC-09: Nested ISR Preemption (Timer IRQ0 preempts UART IRQ2 mid-ISR)
    sim.run_scenario("nested_preemption")
    nested_depth = len(sim.cpu.call_stack) - 1
    top_frame = sim.cpu.call_stack[-1]["frame"]
    sim.drain_pipeline()
    add_case(
        "TC-09",
        "Nested ISR Preemption & Stack Unwind",
        "Depth=2 inside ISR_TIMER while preempting ISR_UART, then unwinds to MAIN",
        f"PeakDepth={nested_depth}, Top={top_frame}, FinalDepth={len(sim.cpu.call_stack)-1}",
        nested_depth == 2 and top_frame == "ISR_TIMER" and len(sim.cpu.call_stack) == 1,
    )

    # TC-10: APB Wait-States & Keyboard-to-UART Echo
    sim.reset()
    sim.set_wait_states(2)
    sim.echo_to_uart = True
    sim.process_key("E")
    uart_tx_reg = sim.memory.read(UART_DATA_REG, record_bus=False)
    add_case(
        "TC-10",
        "APB Bus Wait-States & KBD->UART ISR Echo",
        "WaitCycles > 0 and UART_DATA_REG receives echoed 'E' (0x45)",
        f"WaitCycles={sim.cpu.wait_cycles}, UART_TX={uart_tx_reg:#04x}",
        sim.cpu.wait_cycles > 0 and uart_tx_reg == ord("E"),
    )

    passed_count = sum(1 for c in cases if c["passed"])
    return {
        "total": len(cases),
        "passed": passed_count,
        "failed": len(cases) - passed_count,
        "cases": cases,
    }


if __name__ == "__main__":
    suite = run_verification_suite()
    print(f"Verification Suite: {suite['passed']}/{suite['total']} PASSED")
    for tc in suite["cases"]:
        mark = "PASS" if tc["passed"] else "FAIL"
        print(f"  [{mark}] {tc['id']} {tc['title']} -> {tc['actual']}")
