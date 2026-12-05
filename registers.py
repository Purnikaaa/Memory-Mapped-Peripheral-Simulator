
# Memory-Mapped Register System

# Register addresses
DATA_REG = 0x00
STATUS_REG = 0x04
CONTROL_REG = 0x08
INTERRUPT_REG = 0x0C


class MemoryMappedRegisters:

    def __init__(self):

        # Create four registers with initial value 0
        self.registers = {
            DATA_REG: 0,
            STATUS_REG: 0,
            CONTROL_REG: 0,
            INTERRUPT_REG: 0
        }

    # Read data from a register
    def read(self, address):

        if address not in self.registers:
            raise ValueError("Invalid register address")

        return self.registers[address]

    # Write data into a register
    def write(self, address, value):

        if address not in self.registers:
            raise ValueError("Invalid register address")

        if not isinstance(value, int) or not 0 <= value <= 255:
            raise ValueError("Register value must be between 0 and 255")

        self.registers[address] = value

    # Display all register values
    def display_registers(self):

        print("\n----- REGISTER STATUS -----")

        for address, value in self.registers.items():
            print(f"Address: {address:#04x} | Value: {value:#04x}")


# Test the register system
if __name__ == "__main__":

    memory = MemoryMappedRegisters()

    # Write a value into the DATA register
    memory.write(DATA_REG, 65)

    # Read the DATA register
    result = memory.read(DATA_REG)

    print("Data stored:", result)

    # Display all registers
    memory.display_registers()
