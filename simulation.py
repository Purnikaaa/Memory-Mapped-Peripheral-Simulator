
from registers import (
    MemoryMappedRegisters,
    DATA_REG,
    STATUS_REG,
    CONTROL_REG,
    INTERRUPT_REG
)

from cpu import CPU
from peripheral import KeyboardPeripheral
from interrupts import InterruptController


class PeripheralSimulation:

    def __init__(self):

        self.memory = MemoryMappedRegisters()
        self.cpu = CPU(self.memory)
        self.keyboard = KeyboardPeripheral()
        self.interrupts = InterruptController()

        self.memory.write(CONTROL_REG, 1)

    def process_key(self, key):

        print("\n========== NEW KEY EVENT ==========")

        # Keyboard generates an event
        data = self.keyboard.press_key(key)

        if data is None:
            return

        # Store keyboard data in DATA register
        self.memory.write(DATA_REG, data)

        # Mark peripheral as ready
        self.memory.write(STATUS_REG, 1)

        print("\nDATA REGISTER UPDATED")

        # Request an interrupt
        interrupt_received = self.interrupts.request_interrupt(
            "Keyboard"
        )

        if interrupt_received:
            self.memory.write(INTERRUPT_REG, 1)

            # CPU handles the interrupt
            self.interrupts.handle_interrupt()

            self.memory.write(INTERRUPT_REG, 0)

        # CPU reads the keyboard data
        value = self.cpu.read_register(DATA_REG)

        print("CPU RECEIVED CHARACTER:", chr(value))

        # Clear status after processing
        self.memory.write(STATUS_REG, 0)

        print("\nFINAL REGISTER VALUES")
        self.memory.display_registers()


# Run simulation
if __name__ == "__main__":

    simulator = PeripheralSimulation()

    print("MEMORY-MAPPED PERIPHERAL SIMULATOR")
    print("Type a character to generate an interrupt.")
    print("Type 'exit' to stop.")

    while True:

        key = input("\nEnter a key: ")

        if key.lower() == "exit":
            print("Simulation stopped.")
            break

        if len(key) == 1:
            simulator.process_key(key)

        else:
            print("Please enter exactly one character.")
