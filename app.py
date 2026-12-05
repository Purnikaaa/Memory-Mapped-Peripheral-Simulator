
import time
import streamlit as st

from visualization import create_architecture_figure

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


# -----------------------------------------
# 1. PAGE CONFIGURATION
# -----------------------------------------

st.set_page_config(
    page_title="NEXUS | Peripheral Simulator",
    page_icon="⌨️",
    layout="wide"
)


# -----------------------------------------
# 2. THEME
# -----------------------------------------

st.markdown("""
<style>

.stApp {
    background-color: #200012;
    color: #E8D4DF;
}

.block-container {
    padding-top: 1.8rem;
    padding-bottom: 2rem;
}

h1, h2, h3, p, label {
    color: #E8D4DF;
}

h1 {
    color: #D49AB5;
}

[data-testid="stMetric"] {
    background: #31091F;
    border: 1px solid #613047;
    padding: 18px;
    border-radius: 12px;
}

[data-testid="stMetricValue"] {
    color: #D49AB5;
}

.panel {
    background: #31091F;
    border: 1px solid #613047;
    border-radius: 12px;
    padding: 16px;
    margin-bottom: 12px;
}

.panel h3 {
    color: #D49AB5;
}

.stButton button,
.stFormSubmitButton button {
    background-color: #713451;
    color: #F5EAF0;
    border: 1px solid #89516D;
    border-radius: 8px;
}

.stButton button:hover,
.stFormSubmitButton button:hover {
    background-color: #8A4567;
    color: white;
    border: 1px solid #B16D8D;
}

hr {
    border-color: #613047;
}

</style>
""", unsafe_allow_html=True)


# -----------------------------------------
# 3. INITIALIZE SIMULATION
# -----------------------------------------

if "memory" not in st.session_state:

    st.session_state.memory = MemoryMappedRegisters()

    st.session_state.cpu = CPU(
        st.session_state.memory
    )

    st.session_state.keyboard = KeyboardPeripheral()

    st.session_state.interrupts = InterruptController()

    st.session_state.memory.write(CONTROL_REG, 1)

    st.session_state.events = []

    st.session_state.cpu_status = "IDLE"

    st.session_state.last_key = "NONE"

    st.session_state.last_interrupt = "INACTIVE"

    st.session_state.auto_index = 0

    st.session_state.active_until = 0


if "interrupt_toggle" not in st.session_state:

    st.session_state.interrupt_toggle = True


memory = st.session_state.memory
cpu = st.session_state.cpu
keyboard = st.session_state.keyboard
interrupts = st.session_state.interrupts


# -----------------------------------------
# 4. PROCESS KEYBOARD EVENT
# -----------------------------------------

def process_key(key):

    data = keyboard.press_key(key)

    if data is None:
        return

    memory.write(DATA_REG, data)

    memory.write(STATUS_REG, 1)

    st.session_state.last_key = key

    st.session_state.cpu_status = "PROCESSING"

    st.session_state.events.append(
        f"Keyboard: Key '{key}' pressed | ASCII: {data}"
    )

    st.session_state.events.append(
        f"DATA REGISTER updated: {data:#04x}"
    )

    interrupt_received = interrupts.request_interrupt(
        "Keyboard"
    )

    if interrupt_received:

        memory.write(INTERRUPT_REG, 1)

        st.session_state.last_interrupt = "HANDLED"

        st.session_state.events.append(
            "Interrupt request received from Keyboard"
        )

        interrupts.handle_interrupt()

        st.session_state.events.append(
            "CPU handled the interrupt successfully"
        )

        memory.write(INTERRUPT_REG, 0)

    else:

        st.session_state.last_interrupt = "DISABLED"

        st.session_state.events.append(
            "Interrupt not generated: Interrupts disabled"
        )

    value = cpu.read_register(DATA_REG)

    st.session_state.events.append(
        f"CPU read DATA REGISTER: {value:#04x}"
    )

    st.session_state.cpu_status = "COMPLETED"

    memory.write(STATUS_REG, 0)

    # Highlight components for one second
    st.session_state.active_until = time.time() + 1.0

    # Keep the latest 30 events
    st.session_state.events = (
        st.session_state.events[-30:]
    )


# -----------------------------------------
# 5. DASHBOARD HEADER
# -----------------------------------------

st.title("⌨️ NEXUS | PERIPHERAL SIM")

st.caption(
    "Memory-Mapped Peripheral Interrupt and Register Simulator"
)

st.markdown("---")


# -----------------------------------------
# 6. SYSTEM OVERVIEW
# -----------------------------------------

st.subheader("System Overview")

col1, col2, col3, col4 = st.columns(4)

with col1:

    st.metric(
        "CPU Status",
        st.session_state.cpu_status
    )

with col2:

    st.metric(
        "Peripheral",
        "CONNECTED"
    )

with col3:

    st.metric(
        "Interrupts",
        st.session_state.last_interrupt
    )

with col4:

    st.metric(
        "Keys Processed",
        keyboard.event_count
    )


# -----------------------------------------
# 7. CONTROLS AND 3D ARCHITECTURE
# -----------------------------------------

st.markdown("---")

left, right = st.columns(
    [0.9, 1.35],
    gap="large"
)


# -----------------------------------------
# LEFT: SIMULATION CONTROLS
# -----------------------------------------

with left:

    st.subheader("Simulation Controls")

    st.markdown("### Manual Mode")

    with st.form("keyboard_form"):

        key_input = st.text_input(
            "Enter a keyboard character",
            max_chars=1,
            placeholder="Example: A"
        )

        manual_submit = st.form_submit_button(
            "⌨️ Press Key",
            use_container_width=True
        )

        if manual_submit:

            if key_input:

                process_key(key_input)

            else:

                st.warning(
                    "Please enter a character."
                )

    st.markdown("---")

    st.markdown("### Automatic Demo")

    demo_keys = ["A", "B", "C", "D", "E"]

    if st.button(
        "▶ Run Next Demo Event",
        use_container_width=True
    ):

        key = demo_keys[
            st.session_state.auto_index
        ]

        process_key(key)

        st.session_state.auto_index = (
            st.session_state.auto_index + 1
        ) % len(demo_keys)

    st.caption(
        "Each click generates the next keyboard event."
    )

    st.markdown("---")

    st.markdown("### Interrupt Control")

    interrupt_setting = st.checkbox(
        "Enable Keyboard Interrupts",
        key="interrupt_toggle"
    )

    if interrupt_setting != interrupts.interrupt_enabled:

        if interrupt_setting:

            interrupts.enable_interrupts()

            memory.write(CONTROL_REG, 1)

        else:

            interrupts.disable_interrupts()

            memory.write(CONTROL_REG, 0)


# -----------------------------------------
# RIGHT: 3D HARDWARE ARCHITECTURE
# -----------------------------------------

@st.fragment(run_every="200ms")
def display_architecture():

    with right:

        st.subheader("3D Hardware Architecture")

        st.caption(
            "Live representation of communication between "
            "the keyboard, registers, CPU and interrupt controller."
        )

        active_components = []

        if time.time() < st.session_state.active_until:

            active_components = [
                "KEYBOARD",
                "REGISTER BANK",
                "CPU"
            ]

            if st.session_state.last_interrupt == "HANDLED":

                active_components.append("INTERRUPT")

        architecture_fig = create_architecture_figure(
            active_components
        )

        st.plotly_chart(
            architecture_fig,
            use_container_width=True,
            config={
                "displayModeBar": True
            },
            key="hardware_architecture"
        )

        st.markdown("**COMPONENT COLOUR GUIDE**")

        legend1, legend2 = st.columns(2)

        with legend1:

            st.markdown("⌨️ Keyboard — Dusty Rose")

            st.markdown("▦ Register Bank — Mauve")

        with legend2:

            st.markdown("⚙️ CPU — Rose Purple")

            st.markdown("⚡ Interrupt — Light Rose")

        if not active_components:

            st.caption(
                "Waiting for the next keyboard event..."
            )

        else:

            st.caption(
                "Keyboard event being processed..."
            )


display_architecture()


# -----------------------------------------
# 8. MEMORY-MAPPED REGISTERS
# -----------------------------------------

st.markdown("---")

st.subheader("Memory-Mapped Register Bank")

register_columns = st.columns(4)

register_info = [
    (
        "DATA REGISTER",
        DATA_REG,
        "Stores keyboard data"
    ),
    (
        "STATUS REGISTER",
        STATUS_REG,
        "Indicates data availability"
    ),
    (
        "CONTROL REGISTER",
        CONTROL_REG,
        "Controls interrupts"
    ),
    (
        "INTERRUPT REGISTER",
        INTERRUPT_REG,
        "Pending interrupt flag"
    )
]

for column, (name, address, description) in zip(
    register_columns,
    register_info
):

    value = memory.read(address)

    with column:

        st.markdown(
            f"""
            <div class="panel">
                <h3>{name}</h3>
                <p>Address: {address:#04x}</p>
                <h2>{value:#04x}</h2>
                <p>{description}</p>
            </div>
            """,
            unsafe_allow_html=True
        )


# -----------------------------------------
# 9. LIVE EVENT MONITOR
# -----------------------------------------

st.markdown("---")

st.subheader("Live Event Monitor")

if st.session_state.events:

    for event in reversed(
        st.session_state.events
    ):

        st.markdown(
            f"""
            <div class="panel">
                {event}
            </div>
            """,
            unsafe_allow_html=True
        )

else:

    st.info(
        "No events yet. Press a key to begin simulation."
    )


# -----------------------------------------
# 10. FOOTER
# -----------------------------------------

st.markdown("---")

st.caption(
    "NEXUS Hardware Simulation Centre | "
    "Python | Streamlit | Plotly | Memory-Mapped I/O"
)
