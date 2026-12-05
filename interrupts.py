
class InterruptController:

    def __init__(self):
        self.interrupt_enabled = True
        self.interrupt_pending = False
        self.interrupt_count = 0
        self.interrupt_log = []

    def enable_interrupts(self):
        self.interrupt_enabled = True
        print("Interrupts ENABLED")

    def disable_interrupts(self):
        self.interrupt_enabled = False
        print("Interrupts DISABLED")

    def request_interrupt(self, source="Keyboard"):

        if not self.interrupt_enabled:
            print("Interrupt ignored: Interrupts are disabled")
            return False

        self.interrupt_pending = True
        self.interrupt_count += 1

        message = f"INTERRUPT: Request received from {source}"

        self.interrupt_log.append(message)

        print(message)

        return True

    def handle_interrupt(self):

        if self.interrupt_pending:
            print("CPU: Interrupt detected")
            print("CPU: Handling interrupt")

            self.interrupt_pending = False

            print("CPU: Interrupt handled successfully")

            return True

        print("CPU: No pending interrupts")
        return False


# Test interrupt controller
if __name__ == "__main__":

    controller = InterruptController()

    controller.request_interrupt("Keyboard")

    controller.handle_interrupt()

    print("Total interrupts:", controller.interrupt_count)
