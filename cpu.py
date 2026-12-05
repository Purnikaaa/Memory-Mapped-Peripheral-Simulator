
from registers import MemoryMappedRegisters


class CPU:

    def __init__(self, memory):
        self.memory = memory
        self.operation_log = []

    def read_register(self, address):
        value = self.memory.read(address)

        message = f"CPU READ: Address {address:#04x} -> Value {value:#04x}"
        self.operation_log.append(message)

        print(message)
        return value

    def write_register(self, address, value):
        self.memory.write(address, value)

        message = f"CPU WRITE: Value {value:#04x} -> Address {address:#04x}"
        self.operation_log.append(message)

        print(message)


# Test CPU operations
if __name__ == "__main__":

    memory = MemoryMappedRegisters()
    processor = CPU(memory)

    # Write keyboard data (ASCII A = 65)
    processor.write_register(0x00, 65)

    # Read keyboard data
    processor.read_register(0x00)

    # Display all registers
    memory.display_registers()
