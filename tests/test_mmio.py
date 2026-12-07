"""Unit and integration tests for Memory-Mapped Peripheral Simulator."""

import unittest

from analytics import run_comparative_benchmark, run_verification_suite
from registers import DATA_REG, MemoryMappedRegisters, UART_DATA_REG
from simulation import PeripheralSimulation


class TestMMIOSimulator(unittest.TestCase):
    def test_register_bounds_and_invalid_address(self):
        mem = MemoryMappedRegisters()
        with self.assertRaises(ValueError):
            mem.read(0x99)
        with self.assertRaises(ValueError):
            mem.write(DATA_REG, 256)
        mem.write(DATA_REG, 0x41)
        self.assertEqual(mem.read(DATA_REG), 0x41)

    def test_full_verification_suite(self):
        report = run_verification_suite()
        self.assertEqual(report["failed"], 0, msg=str(report["cases"]))
        self.assertEqual(report["passed"], 10)

    def test_step_by_step_pipeline(self):
        sim = PeripheralSimulation()
        sim.step_mode = True
        sim.process_key("A", step_only=True)
        self.assertEqual(sim.last_stage["stage"], "T1_PERIPHERAL_LATCH")
        self.assertEqual(sim.memory.read(DATA_REG, record_bus=False), ord("A"))

        for expected_stage in ("T2_IRQ_ASSERT", "T3_CPU_IRQ_ACK", "T4_MMIO_READ", "T5_EOI_CLEAR"):
            sim.step_cycle()
            self.assertEqual(sim.last_stage["stage"], expected_stage)

        self.assertEqual(sim.cpu.r0, ord("A"))
        self.assertEqual(sim.cpu.state, "IDLE")

    def test_nested_preemption_and_echo(self):
        sim = PeripheralSimulation()
        sim.run_scenario("nested_preemption")
        self.assertEqual(len(sim.cpu.call_stack), 3)
        self.assertEqual(sim.cpu.call_stack[-1]["frame"], "ISR_TIMER")
        sim.drain_pipeline()
        self.assertEqual(len(sim.cpu.call_stack), 1)

        sim.reset()
        sim.echo_to_uart = True
        sim.process_key("Z")
        self.assertEqual(sim.memory.read(UART_DATA_REG, record_bus=False), ord("Z"))

    def test_benchmark_efficiency(self):
        bench = run_comparative_benchmark(idle_ticks=20, event_count=4)
        self.assertGreater(bench["interrupt"]["cpu_efficiency_pct"], bench["polling"]["cpu_efficiency_pct"])
        self.assertGreater(bench["interrupt_ws2"]["total_cycles"], bench["interrupt"]["total_cycles"])
        self.assertLess(bench["interrupt"]["bus_reads"], bench["polling"]["bus_reads"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
