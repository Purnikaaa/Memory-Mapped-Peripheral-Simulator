
import streamlit as st

# -----------------------------------------
# 1. PAGE CONFIGURATION
# -----------------------------------------

st.set_page_config(
    page_title="Peripheral Interrupt Simulator",
    page_icon="⌨️",
    layout="wide"
)

# -----------------------------------------
# 2. CUSTOM DESIGN
# -----------------------------------------

st.markdown("""
<style>

.stApp {
    background-color: #0A0911;
    color: #F7EAF2;
}

.block-container {
    padding-top: 2rem;
    padding-bottom: 2rem;
}

h1, h2, h3, p, label {
    color: #F7EAF2;
}

[data-testid="stMetric"] {
    background-color: #19131F;
    border: 1px solid #39283A;
    padding: 18px;
    border-radius: 12px;
}

[data-testid="stMetricValue"] {
    color: #F06AAB;
}

.panel {
    background-color: #19131F;
    border: 1px solid #39283A;
    border-radius: 12px;
    padding: 20px;
    margin-bottom: 15px;
}

.status {
    color: #F06AAB;
    font-weight: bold;
}

</style>
""", unsafe_allow_html=True)

# -----------------------------------------
# 3. DASHBOARD HEADER
# -----------------------------------------

st.title("⌨️ NEXUS | PERIPHERAL SIM")
st.caption("Memory-Mapped Peripheral Interrupt and Register Simulator")

st.markdown("---")

# -----------------------------------------
# 4. SYSTEM STATUS
# -----------------------------------------

st.subheader("System Overview")

col1, col2, col3 = st.columns(3)

with col1:
    st.metric("CPU Status", "IDLE")

with col2:
    st.metric("Peripheral", "CONNECTED")

with col3:
    st.metric("Interrupt", "INACTIVE")

# -----------------------------------------
# 5. REGISTER DISPLAY
# -----------------------------------------

st.markdown("---")
st.subheader("Memory-Mapped Registers")

reg1, reg2 = st.columns(2)

with reg1:
    st.markdown("""
    <div class="panel">
        <h3>DATA REGISTER</h3>
        <p>Address: 0x00</p>
        <h2>EMPTY</h2>
        <p>Stores data received from the keyboard.</p>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="panel">
        <h3>CONTROL REGISTER</h3>
        <p>Address: 0x08</p>
        <h2>0x00</h2>
        <p>Controls whether interrupts are enabled.</p>
    </div>
    """, unsafe_allow_html=True)

with reg2:
    st.markdown("""
    <div class="panel">
        <h3>STATUS REGISTER</h3>
        <p>Address: 0x04</p>
        <h2>NOT READY</h2>
        <p>Indicates whether peripheral data is available.</p>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="panel">
        <h3>INTERRUPT REGISTER</h3>
        <p>Address: 0x0C</p>
        <h2>0x00</h2>
        <p>Stores pending interrupt information.</p>
    </div>
    """, unsafe_allow_html=True)

# -----------------------------------------
# 6. FOOTER
# -----------------------------------------

st.markdown("---")
st.caption("NEXUS Hardware Simulation Centre | Python + Streamlit")
