
class KeyboardPeripheral:

    def __init__(self):
        self.connected = True
        self.last_key = None
        self.event_count = 0

    def press_key(self, key):

        if not self.connected:
            print("Keyboard is disconnected!")
            return None

        if len(key) != 1:
            print("Please enter a single character.")
            return None

        self.last_key = key
        self.event_count += 1

        print(f"Keyboard Event: Key '{key}' pressed")
        print(f"ASCII Value: {ord(key)}")

        return ord(key)


# Test keyboard peripheral
if __name__ == "__main__":

    keyboard = KeyboardPeripheral()

    key = input("Press a keyboard key: ")

    if key:
        keyboard.press_key(key)
