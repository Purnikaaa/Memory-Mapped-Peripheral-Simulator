import { HardwareScene3D } from './scene3d.js';
import { drawBenchmarkChart, drawWaveform } from './waveform.js';

const KEYPAD_CHARS = ['A', 'B', 'C', 'D', 'E', 'F', '1', '2', '3', '4', 'Q', 'W', 'R', 'S', 'X', 'Z', '0', '!'];
const PIPE_STAGES = ['T1_PERIPHERAL_LATCH', 'T2_IRQ_ASSERT', 'T3_CPU_IRQ_ACK', 'T4_MMIO_READ', 'T5_EOI_CLEAR'];

let scene3d = null;
let lastState = null;
let liveKeyboardCapture = false;
let isAnimatingFrames = false;

async function api(url, method = 'GET', body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'API Error');
  }
  return res.json();
}

function renderKPIs(state) {
  document.getElementById('kpi-cycle').textContent = state.cycle;
  document.getElementById('kpi-cpu-state').textContent = state.cpu.state;
  document.getElementById('kpi-nest').textContent = state.cpu.nesting_depth;
  document.getElementById('kpi-irqs').textContent = state.interrupts.interrupt_count;
  document.getElementById('kpi-eff').textContent = `${state.metrics.cpu_efficiency_pct}%`;

  const isIrq = state.cpu.mode === 'INTERRUPT';
  document.getElementById('mode-irq').classList.toggle('active', isIrq);
  document.getElementById('mode-poll').classList.toggle('active', !isIrq);
  document.getElementById('sel-wait-states').value = String(state.cpu.wait_states);

  const stepBtn = document.getElementById('btn-step-toggle');
  stepBtn.textContent = `Step: ${state.step_mode ? 'ON' : 'OFF'}`;
  stepBtn.classList.toggle('active', state.step_mode);
}

function renderPipelineStage(stageObj) {
  if (!stageObj) return;
  document.getElementById('stage-label').textContent = stageObj.label;
  document.getElementById('stage-bus').textContent = `ADDR: ${stageObj.addr_bus} | DATA: ${stageObj.data_bus} | ${stageObj.rw}`;

  const currentIdx = PIPE_STAGES.indexOf(stageObj.stage);
  document.querySelectorAll('.pipe-step').forEach((el) => {
    const s = el.dataset.stage;
    const idx = PIPE_STAGES.indexOf(s);
    el.classList.remove('active', 'done');
    if (s === stageObj.stage || (stageObj.stage === 'T2_POLL_SPIN' && s === 'T2_IRQ_ASSERT') || (stageObj.stage === 'T5_POLL_CLEAR' && s === 'T5_EOI_CLEAR') || (stageObj.stage === 'T4_UART_ECHO' && s === 'T4_MMIO_READ')) {
      el.classList.add('active');
    } else if (currentIdx > -1 && idx < currentIdx) {
      el.classList.add('done');
    }
  });

  // Update SVG Block Diagram highlights
  document.querySelectorAll('.arch-box').forEach((b) => b.classList.remove('active'));
  for (const node of stageObj.active_components || []) {
    document.getElementById(`b-${node}`)?.classList.add('active');
  }
  document.querySelectorAll('.arch-wire').forEach((w) => {
    w.classList.remove('active-data', 'active-addr', 'active-irq', 'active-ctrl');
  });
  for (const p of stageObj.pulses || []) {
    const cls = `active-${(p.bus || 'DATA').toLowerCase()}`;
    if ((p.from === 'KEYBOARD' && p.to === 'REGISTER_BANK')) document.getElementById('w-kbd-reg')?.classList.add(cls);
    if ((p.from === 'TIMER' && p.to === 'REGISTER_BANK')) document.getElementById('w-tmr-reg')?.classList.add(cls);
    if ((p.from === 'UART' && p.to === 'REGISTER_BANK') || (p.from === 'REGISTER_BANK' && p.to === 'UART')) document.getElementById('w-uart-reg')?.classList.add(cls);
    if (p.from === 'KEYBOARD' && p.to === 'INTC') document.getElementById('w-kbd-intc')?.classList.add(cls);
    if (p.from === 'TIMER' && p.to === 'INTC') document.getElementById('w-tmr-intc')?.classList.add(cls);
    if (p.from === 'UART' && p.to === 'INTC') document.getElementById('w-uart-intc')?.classList.add(cls);
    if ((p.from === 'INTC' && p.to === 'CPU') || (p.from === 'CPU' && p.to === 'INTC')) document.getElementById('w-intc-cpu')?.classList.add(cls);
    if (p.from === 'CPU' && p.to === 'REGISTER_BANK') document.getElementById('w-cpu-reg-addr')?.classList.add(cls);
    if (p.from === 'REGISTER_BANK' && p.to === 'CPU') document.getElementById('w-cpu-reg-data')?.classList.add(cls);
  }
}

function renderCPUAndFirmware(state) {
  const cpu = state.cpu;
  document.getElementById('cpu-pc').textContent = cpu.pc;
  document.getElementById('cpu-sp').textContent = cpu.sp;
  document.getElementById('cpu-r0').textContent = `${cpu.r0_hex}${cpu.r0_char ? ` '${cpu.r0_char}'` : ''}`;
  document.getElementById('cpu-psr').textContent = cpu.psr;
  document.getElementById('cpu-vec-badge').textContent = `VEC: ${cpu.active_vector}`;

  const svgRegs = document.getElementById('svg-cpu-regs');
  const svgState = document.getElementById('svg-cpu-state');
  if (svgRegs) svgRegs.textContent = `PC:${cpu.pc} R0:${cpu.r0_hex}`;
  if (svgState) svgState.textContent = `STATE: ${cpu.state}`;

  // Call Stack
  const stackEl = document.getElementById('call-stack-list');
  stackEl.innerHTML = [...cpu.call_stack].reverse().map((fr, idx) => `
    <div class="stack-frame ${idx === 0 ? 'top' : ''}">
      <span>${fr.frame} (Vec ${fr.vector})</span>
      <span>PC=${fr.pc} Prio=${fr.prio}</span>
    </div>
  `).join('');

  // Firmware Disassembly
  const disasmEl = document.getElementById('disasm-box');
  disasmEl.innerHTML = cpu.firmware.map((line) => `
    <div class="disasm-line ${line.addr.toLowerCase() === cpu.pc.toLowerCase() ? 'pc-active' : ''}">
      <span class="disasm-addr">${line.addr}</span>
      <span class="disasm-asm">${line.asm}</span>
      <span class="disasm-cmt">; ${line.comment}</span>
    </div>
  `).join('');

  const activeRow = disasmEl.querySelector('.pc-active');
  if (activeRow) activeRow.scrollIntoView({ block: 'nearest' });
}

function renderControls(state) {
  document.getElementById('last-key-badge').textContent = `LAST: ${state.last_key}`;
  document.getElementById('sw-global-irq').checked = state.interrupts.global_enabled;
  document.getElementById('sw-kbd-conn').checked = state.peripherals.keyboard.connected;
  document.getElementById('sw-irq0').checked = state.interrupts.channel_enabled['0'];
  document.getElementById('sw-irq1').checked = state.interrupts.channel_enabled['1'];
  document.getElementById('sw-irq2').checked = state.interrupts.channel_enabled['2'];
  document.getElementById('sw-echo-uart').checked = state.echo_to_uart;

  const kbd = state.peripherals.keyboard;
  document.getElementById('fifo-stats').textContent = `${kbd.fifo_depth} / ${kbd.fifo_capacity} (Overruns: ${kbd.overrun_count})`;
  const strip = document.getElementById('fifo-strip');
  strip.innerHTML = '';
  for (let i = 0; i < kbd.fifo_capacity; i++) {
    const cell = document.createElement('div');
    const filled = i < kbd.fifo.length;
    cell.className = `fifo-cell${filled ? ' filled' : ''}`;
    cell.textContent = filled ? kbd.fifo[i] : '.';
    strip.appendChild(cell);
  }
}

function renderRegisters(state) {
  const container = document.getElementById('register-list');
  container.innerHTML = '';
  for (const reg of state.registers) {
    const item = document.createElement('div');
    item.className = 'reg-item';
    item.innerHTML = `
      <div class="reg-top">
        <div>
          <span class="reg-addr">${reg.address_hex}</span>
          <span class="reg-name">${reg.name}</span>
          <span class="card-sub">[${reg.access}]</span>
        </div>
        <div class="reg-vals">${reg.hex} <span style="color:var(--text-muted);font-weight:400;">(${reg.value})</span></div>
      </div>
      <div style="font-size:10px;color:var(--text-secondary);">${reg.description}</div>
      <div class="bit-row">
        ${reg.bits.map((b) => `
          <div class="bit-cell ${b.value ? 'on' : ''}" data-addr="${reg.address}" data-bit="${b.bit}" data-val="${reg.value}" title="Bit ${b.bit} (${b.label}) — click to toggle">
            <span class="b-val">${b.value}</span>
            <span class="b-lbl">${b.label}</span>
          </div>
        `).join('')}
      </div>
    `;
    container.appendChild(item);
  }

  container.querySelectorAll('.bit-cell').forEach((el) => {
    el.addEventListener('click', async () => {
      const addr = Number(el.dataset.addr);
      const bit = Number(el.dataset.bit);
      const cur = Number(el.dataset.val);
      const next = cur ^ (1 << bit);
      applyState(await api('/api/register/write', 'POST', { address: addr, value: next }));
    });
  });
}

function renderAnalyzer(state) {
  drawWaveform(document.getElementById('waveform-canvas'), state.waveform);
  document.getElementById('bus-counts').textContent = `R:${state.metrics.bus_reads} / W:${state.metrics.bus_writes} / WS:${state.metrics.wait_cycles}`;

  const busEl = document.getElementById('bus-log-list');
  busEl.innerHTML = state.bus_log.map((tx) => `
    <div class="log-row">
      <span class="log-cyc">C${tx.cycle}</span>
      <span class="log-cat">${tx.master} ${tx.op}</span>
      <span style="font-family:var(--font-mono);font-size:10.5px;">${tx.address} (${tx.register}) = <strong style="color:var(--amber-bright);">${tx.value}</strong></span>
    </div>
  `).join('') || '<div style="font-size:11px;color:var(--text-muted);">No bus transactions yet.</div>';

  const evtEl = document.getElementById('event-log-list');
  evtEl.innerHTML = state.events.map((ev) => `
    <div class="log-row">
      <span class="log-cyc">C${ev.cycle}</span>
      <span class="log-cat ${ev.category}">${ev.category}</span>
      <span>${ev.message}</span>
    </div>
  `).join('') || '<div style="font-size:11px;color:var(--text-muted);">No hardware events yet.</div>';
}

async function applyState(data) {
  lastState = data;
  renderKPIs(data);
  renderCPUAndFirmware(data);
  renderControls(data);
  renderRegisters(data);
  renderAnalyzer(data);
  scene3d?.updateHardwareState(data);

  const frames = data.frames || [];
  if (frames.length > 1 && !isAnimatingFrames) {
    isAnimatingFrames = true;
    for (const frame of frames) {
      renderPipelineStage(frame);
      scene3d?.playStageFrame(frame);
      await new Promise((r) => setTimeout(r, 240));
    }
    isAnimatingFrames = false;
  } else if (frames.length === 1) {
    renderPipelineStage(frames[0]);
    scene3d?.playStageFrame(frames[0]);
  } else {
    renderPipelineStage(data.last_stage);
  }
}

async function triggerKey(ch) {
  if (!ch) return;
  scene3d?.animateKeycap(ch[0]);
  await applyState(await api('/api/key', 'POST', { key: ch }));
}

async function runTests() {
  const res = await api('/api/tests');
  const el = document.getElementById('test-results-list');
  el.innerHTML = `
    <div style="font-size:11px;margin-bottom:7px;color:var(--emerald-bright);font-weight:700;font-family:var(--font-mono);">
      SUITE RESULT: ${res.passed} / ${res.total} PASSED
    </div>
  ` + res.cases.map((tc) => `
    <div class="tc-row">
      <div class="tc-head">
        <strong>${tc.id}: ${tc.title}</strong>
        <span class="${tc.passed ? 'badge-pass' : 'badge-fail'}">${tc.passed ? 'PASS' : 'FAIL'}</span>
      </div>
      <div style="color:var(--text-secondary);">Expected: ${tc.expected}</div>
      <div style="font-family:var(--font-mono);font-size:10px;color:var(--amber-bright);margin-top:2px;">Actual: ${tc.actual}</div>
    </div>
  `).join('');
}

async function runBenchmark() {
  const bench = await api('/api/benchmark?idle_ticks=25&events=5');
  drawBenchmarkChart(document.getElementById('bench-canvas'), bench);
  document.getElementById('bench-summary').innerHTML = `
    <strong>Workload:</strong> ${bench.workload} | IRQ (0 WS): <strong>${bench.interrupt.cpu_efficiency_pct}%</strong> eff,
    IRQ (2 WS): <strong>${bench.interrupt_ws2.total_cycles}c</strong>, Polling: <strong>${bench.polling.cpu_efficiency_pct}%</strong> eff (${bench.speedup_bus_reads}x more bus reads).
  `;
}

function initUI() {
  const kp = document.getElementById('keypad-grid');
  KEYPAD_CHARS.forEach((ch) => {
    const btn = document.createElement('button');
    btn.className = 'keycap';
    btn.textContent = ch;
    btn.addEventListener('click', () => triggerKey(ch));
    kp.appendChild(btn);
  });

  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('active'));
      document.querySelectorAll('.tab-pane').forEach((p) => p.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add('active');
      if (btn.dataset.tab === 'analyzer' && lastState) {
        drawWaveform(document.getElementById('waveform-canvas'), lastState.waveform);
      }
      if (btn.dataset.tab === 'tests') {
        runBenchmark();
      }
    });
  });

  document.getElementById('mode-irq').addEventListener('click', async () => {
    applyState(await api('/api/control', 'POST', { mode: 'INTERRUPT' }));
  });
  document.getElementById('mode-poll').addEventListener('click', async () => {
    applyState(await api('/api/control', 'POST', { mode: 'POLLING' }));
  });
  document.getElementById('sel-wait-states').addEventListener('change', async (e) => {
    applyState(await api('/api/control', 'POST', { wait_states: Number(e.target.value) }));
  });
  document.getElementById('btn-step-toggle').addEventListener('click', async () => {
    applyState(await api('/api/control', 'POST', { step_mode: !(lastState?.step_mode) }));
  });
  document.getElementById('btn-step-clock').addEventListener('click', async () => {
    applyState(await api('/api/step', 'POST'));
  });
  document.getElementById('btn-reset').addEventListener('click', async () => {
    applyState(await api('/api/reset', 'POST'));
  });

  const qInput = document.getElementById('quick-char-input');
  document.getElementById('btn-send-key').addEventListener('click', () => {
    const val = qInput.value.trim() || 'A';
    triggerKey(val);
    qInput.value = '';
  });
  qInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      document.getElementById('btn-send-key').click();
    }
  });
  document.getElementById('btn-fire-timer').addEventListener('click', async () => {
    applyState(await api('/api/timer/tick?force_timeout=true', 'POST'));
  });
  document.getElementById('btn-fire-uart').addEventListener('click', async () => {
    applyState(await api('/api/uart', 'POST', { text: 'OK' }));
  });

  document.getElementById('sw-global-irq').addEventListener('change', async (e) => {
    applyState(await api('/api/control', 'POST', { global_irq: e.target.checked }));
  });
  document.getElementById('sw-kbd-conn').addEventListener('change', async (e) => {
    applyState(await api('/api/control', 'POST', { keyboard_connected: e.target.checked }));
  });
  document.getElementById('sw-echo-uart').addEventListener('change', async (e) => {
    applyState(await api('/api/control', 'POST', { echo_to_uart: e.target.checked }));
  });
  for (const [id, ch] of [['sw-irq0', '0'], ['sw-irq1', '1'], ['sw-irq2', '2']]) {
    document.getElementById(id).addEventListener('change', async (e) => {
      applyState(await api('/api/control', 'POST', { channel_irq: { [ch]: e.target.checked } }));
    });
  }

  document.querySelectorAll('.scenario-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const data = await api(`/api/scenario/${btn.dataset.scenario}`, 'POST');
      await applyState(data);
      if (data.extra?.summary) {
        document.getElementById('stage-label').textContent = `${data.extra.title}: ${data.extra.summary}`;
      }
    });
  });

  document.getElementById('btn-mmio-write').addEventListener('click', async () => {
    const addr = Number(document.getElementById('mmio-addr-select').value);
    const raw = document.getElementById('mmio-val-input').value.trim();
    const val = raw.startsWith('0x') ? parseInt(raw, 16) : parseInt(raw, 10);
    if (Number.isNaN(val) || val < 0 || val > 255) return alert('Enter value 0..255 or 0x00..0xFF');
    applyState(await api('/api/register/write', 'POST', { address: addr, value: val }));
  });
  document.getElementById('btn-mmio-read').addEventListener('click', async () => {
    const addr = Number(document.getElementById('mmio-addr-select').value);
    applyState(await api('/api/register/read', 'POST', { address: addr }));
  });

  document.querySelectorAll('.cam-btn[data-cam]').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.cam-btn[data-cam]').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      scene3d?.setCameraPreset(btn.dataset.cam);
    });
  });
  document.getElementById('btn-orbit').addEventListener('click', (e) => {
    const active = e.target.classList.toggle('active');
    scene3d?.setAutoOrbit(active);
  });

  const liveBtn = document.getElementById('btn-live-kbd');
  liveBtn.addEventListener('click', () => {
    liveKeyboardCapture = !liveKeyboardCapture;
    liveBtn.classList.toggle('active', liveKeyboardCapture);
    liveBtn.textContent = `Physical Keyboard: ${liveKeyboardCapture ? 'ON' : 'OFF'}`;
  });
  window.addEventListener('keydown', (e) => {
    if (!liveKeyboardCapture) return;
    if (document.activeElement?.tagName === 'INPUT' || document.activeElement?.tagName === 'SELECT') return;
    if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      triggerKey(e.key);
    }
  });

  document.getElementById('btn-run-bench').addEventListener('click', runBenchmark);
  document.getElementById('btn-run-tests').addEventListener('click', runTests);
}

async function boot() {
  const tooltip = document.getElementById('tooltip3d');
  try {
    scene3d = new HardwareScene3D(document.getElementById('canvas3d'), {
      onKeyPress: (ch) => triggerKey(ch),
      onSelectNode: (nodeId, title) => {
        document.getElementById('selected-node-hud').textContent = title;
        if (nodeId === 'REGISTER_BANK') {
          document.querySelector('.tab-btn[data-tab="registers"]').click();
        }
      },
      onHoverChange: (info) => {
        if (!info.visible) {
          tooltip.style.display = 'none';
        } else {
          tooltip.style.display = 'block';
          tooltip.style.left = `${info.x}px`;
          tooltip.style.top = `${info.y}px`;
          tooltip.innerHTML = `<strong style="color:#ff9a3c;">${info.title}</strong><br><span style="color:#8ea398;">${info.subtitle}</span>`;
        }
      },
    });
  } catch (err) {
    console.error('3D WebGL initialization error:', err);
    document.getElementById('stage-label').textContent = `3D Scene Notice: ${err.message}`;
  }

  initUI();
  const state = await api('/api/state');
  await applyState(state);
  await runTests();
}

boot();
