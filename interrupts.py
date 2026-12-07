"""Prioritized Interrupt Controller (NVIC / PIC) with Nesting Stack.

Supports 3 hardware interrupt channels with fixed hardware priority:
  - IRQ0: Timer    (Vector 0x20, Priority 0 - Highest)
  - IRQ1: Keyboard (Vector 0x21, Priority 1)
  - IRQ2: UART     (Vector 0x22, Priority 2 - Lowest)

Supports nested preemption: an incoming IRQ with strictly higher priority
(lower numeric priority value) preempts a currently executing lower-priority ISR.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class IRQChannel:
    irq_id: int
    name: str
    vector: int
    priority: int  # 0 is highest


CHANNELS: Dict[str, IRQChannel] = {
    "Timer": IRQChannel(irq_id=0, name="Timer", vector=0x20, priority=0),
    "Keyboard": IRQChannel(irq_id=1, name="Keyboard", vector=0x21, priority=1),
    "UART": IRQChannel(irq_id=2, name="UART", vector=0x22, priority=2),
}

BY_ID: Dict[int, IRQChannel] = {c.irq_id: c for c in CHANNELS.values()}


class InterruptController:
    """Multi-channel prioritized Interrupt Controller with ISR nesting stack."""

    def __init__(self) -> None:
        self.interrupt_enabled: bool = True
        self.channel_enabled: Dict[int, bool] = {0: True, 1: True, 2: True}
        self.pending_mask: int = 0
        self.active_stack: List[int] = []  # Stack of active IRQ IDs (innermost last)
        self.interrupt_pending: bool = False
        self.interrupt_count: int = 0
        self.masked_count: int = 0
        self.handled_counts: Dict[str, int] = {"Timer": 0, "Keyboard": 0, "UART": 0}
        self.preemption_count: int = 0
        self.interrupt_log: List[str] = []

    @property
    def active_irq(self) -> Optional[int]:
        return self.active_stack[-1] if self.active_stack else None

    def reset(self) -> None:
        self.interrupt_enabled = True
        self.channel_enabled = {0: True, 1: True, 2: True}
        self.pending_mask = 0
        self.active_stack.clear()
        self.interrupt_pending = False
        self.interrupt_count = 0
        self.masked_count = 0
        self.handled_counts = {"Timer": 0, "Keyboard": 0, "UART": 0}
        self.preemption_count = 0
        self.interrupt_log.clear()

    def enable_interrupts(self, verbose: bool = True) -> None:
        self.interrupt_enabled = True
        if verbose:
            print("Interrupts ENABLED")

    def disable_interrupts(self, verbose: bool = True) -> None:
        self.interrupt_enabled = False
        if verbose:
            print("Interrupts DISABLED")

    def set_channel_enable(self, irq_id: int, enabled: bool) -> None:
        if irq_id in self.channel_enabled:
            self.channel_enabled[irq_id] = enabled

    def request_interrupt(self, source: str = "Keyboard", verbose: bool = True) -> bool:
        channel = CHANNELS.get(source, CHANNELS["Keyboard"])
        if not self.interrupt_enabled or not self.channel_enabled.get(channel.irq_id, True):
            self.masked_count += 1
            msg = f"MASKED: IRQ{channel.irq_id} ({channel.name}) suppressed by interrupt mask"
            self.interrupt_log.append(msg)
            if len(self.interrupt_log) > 100:
                self.interrupt_log = self.interrupt_log[-100:]
            if verbose:
                print(msg)
            return False

        was_busy = bool(self.pending_mask) or bool(self.active_stack)
        self.pending_mask |= (1 << channel.irq_id)
        self.interrupt_pending = True
        self.interrupt_count += 1
        if was_busy and (self.active_irq is None or channel.priority < BY_ID[self.active_irq].priority):
            self.preemption_count += 1

        msg = f"IRQ{channel.irq_id} ASSERTED: {channel.name} (Vector {channel.vector:#04x}, Prio {channel.priority})"
        self.interrupt_log.append(msg)
        if len(self.interrupt_log) > 100:
            self.interrupt_log = self.interrupt_log[-100:]
        if verbose:
            print(msg)
        return True

    def next_highest_pending(self) -> Optional[IRQChannel]:
        if not self.interrupt_enabled:
            return None
        current_prio = BY_ID[self.active_irq].priority if self.active_irq is not None else 99
        for irq_id in (0, 1, 2):
            if (self.pending_mask & (1 << irq_id)) and self.channel_enabled.get(irq_id, True):
                if BY_ID[irq_id].priority < current_prio:
                    return BY_ID[irq_id]
        return None

    def acknowledge_interrupt(self) -> Optional[IRQChannel]:
        ch = self.next_highest_pending()
        if ch is None:
            return None
        self.active_stack.append(ch.irq_id)
        self.pending_mask &= ~(1 << ch.irq_id)
        self.interrupt_pending = self.pending_mask != 0
        return ch

    def complete_interrupt(self) -> Optional[IRQChannel]:
        if not self.active_stack:
            return None
        irq_id = self.active_stack.pop()
        ch = BY_ID[irq_id]
        self.handled_counts[ch.name] = self.handled_counts.get(ch.name, 0) + 1
        return ch

    def handle_interrupt(self, verbose: bool = True) -> bool:
        ch = self.acknowledge_interrupt()
        if ch is None:
            if verbose:
                print("CPU: No pending interrupts")
            return False
        if verbose:
            print(f"CPU: Handling IRQ{ch.irq_id} ({ch.name}) -> Vector {ch.vector:#04x}")
        self.complete_interrupt()
        if verbose:
            print("CPU: Interrupt handled successfully")
        return True

    def snapshot(self) -> dict:
        winner = self.next_highest_pending()
        return {
            "global_enabled": self.interrupt_enabled,
            "channel_enabled": {str(k): v for k, v in self.channel_enabled.items()},
            "pending_mask": self.pending_mask,
            "active_irq": self.active_irq,
            "active_stack": [BY_ID[i].name for i in self.active_stack],
            "active_channel": BY_ID[self.active_irq].name if self.active_irq is not None else None,
            "active_vector": f"{BY_ID[self.active_irq].vector:#04x}" if self.active_irq is not None else None,
            "next_winner": winner.name if winner else None,
            "interrupt_count": self.interrupt_count,
            "masked_count": self.masked_count,
            "preemption_count": self.preemption_count,
            "handled_counts": dict(self.handled_counts),
        }
