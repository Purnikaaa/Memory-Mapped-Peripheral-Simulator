/**
 * Digital Logic Analyzer Waveform & 3-Way Benchmark Chart Renderers.
 */

export function drawWaveform(canvas, samples) {
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth || 420;
  const h = canvas.clientHeight || 220;
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
  }
  ctx.save();
  ctx.scale(dpr, dpr);

  ctx.fillStyle = '#070a09';
  ctx.fillRect(0, 0, w, h);

  const data = samples && samples.length ? samples.slice(-18) : [];
  const leftPad = 68;
  const rightPad = 10;
  const plotW = w - leftPad - rightPad;
  const channels = [
    { label: 'CLK',   color: '#22c58b', type: 'clk' },
    { label: 'IRQ0',  color: '#38bdf8', key: 'irq0', type: 'bit' },
    { label: 'IRQ1',  color: '#f43f5e', key: 'irq1', type: 'bit' },
    { label: 'IRQ2',  color: '#e87a14', key: 'irq2', type: 'bit' },
    { label: 'INTA#', color: '#facc15', key: 'inta', type: 'bit' },
    { label: 'ADDR',  color: '#22c58b', field: 'addr', type: 'bus' },
    { label: 'DATA',  color: '#e87a14', field: 'data', type: 'bus' },
  ];

  const rowH = (h - 18) / channels.length;
  const cols = Math.max(8, data.length);
  const stepX = plotW / cols;

  ctx.strokeStyle = 'rgba(255, 255, 255, 0.05)';
  ctx.lineWidth = 1;
  for (let i = 0; i <= cols; i++) {
    const x = leftPad + i * stepX;
    ctx.beginPath();
    ctx.moveTo(x, 6);
    ctx.lineTo(x, h - 8);
    ctx.stroke();
  }

  channels.forEach((ch, idx) => {
    const yTop = 8 + idx * rowH;
    const yMid = yTop + rowH * 0.54;
    const yHigh = yTop + rowH * 0.2;
    const yLow = yTop + rowH * 0.82;

    ctx.fillStyle = ch.color;
    ctx.font = '700 9.5px "JetBrains Mono", monospace';
    ctx.fillText(ch.label, 8, yMid + 3);

    if (!data.length) return;

    ctx.strokeStyle = ch.color;
    ctx.lineWidth = 1.6;

    if (ch.type === 'clk') {
      ctx.beginPath();
      data.forEach((_, i) => {
        const x0 = leftPad + i * stepX;
        const xm = x0 + stepX * 0.5;
        const x1 = x0 + stepX;
        if (i === 0) ctx.moveTo(x0, yLow);
        ctx.lineTo(x0, yHigh);
        ctx.lineTo(xm, yHigh);
        ctx.lineTo(xm, yLow);
        ctx.lineTo(x1, yLow);
      });
      ctx.stroke();
    } else if (ch.type === 'bit') {
      ctx.beginPath();
      let prevY = yLow;
      data.forEach((s, i) => {
        const x0 = leftPad + i * stepX;
        const x1 = x0 + stepX;
        const y = s[ch.key] ? yHigh : yLow;
        if (i === 0) {
          ctx.moveTo(x0, y);
        } else {
          if (y !== prevY) ctx.lineTo(x0, y);
          ctx.lineTo(x1, y);
        }
        prevY = y;
      });
      ctx.stroke();
    } else if (ch.type === 'bus') {
      data.forEach((s, i) => {
        const x0 = leftPad + i * stepX + 1;
        const bw = Math.max(8, stepX - 2);
        const active = s.rw !== 'IDLE';
        ctx.fillStyle = active ? 'rgba(232, 122, 20, 0.14)' : 'rgba(255, 255, 255, 0.02)';
        ctx.strokeStyle = active ? ch.color : 'rgba(255, 255, 255, 0.09)';
        ctx.fillRect(x0, yHigh, bw, yLow - yHigh);
        ctx.strokeRect(x0, yHigh, bw, yLow - yHigh);
        if (stepX > 26 && active) {
          ctx.fillStyle = '#e8f0ec';
          ctx.font = '8.5px "JetBrains Mono", monospace';
          ctx.fillText(s[ch.field], x0 + 3, yMid + 3);
        }
      });
    }
  });

  ctx.restore();
}

export function drawBenchmarkChart(canvas, bench) {
  if (!canvas || !bench) return;
  const ctx = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth || 420;
  const h = canvas.clientHeight || 185;
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
  }
  ctx.save();
  ctx.scale(dpr, dpr);

  ctx.fillStyle = '#070a09';
  ctx.fillRect(0, 0, w, h);

  const ws2 = bench.interrupt_ws2 || bench.interrupt;
  const rows = [
    {
      label: 'CPU Efficiency (%)',
      irq: bench.interrupt.cpu_efficiency_pct,
      ws2: ws2.cpu_efficiency_pct,
      poll: bench.polling.cpu_efficiency_pct,
      max: 100,
      unit: '%',
    },
    {
      label: 'Bus Reads',
      irq: bench.interrupt.bus_reads,
      ws2: ws2.bus_reads,
      poll: bench.polling.bus_reads,
      max: Math.max(bench.polling.bus_reads, 1),
      unit: '',
    },
    {
      label: 'Total Cycles',
      irq: bench.interrupt.total_cycles,
      ws2: ws2.total_cycles,
      poll: bench.polling.total_cycles,
      max: Math.max(bench.polling.total_cycles, ws2.total_cycles, 1),
      unit: 'c',
    },
  ];

  // Legend
  ctx.font = '700 9.5px "JetBrains Mono", monospace';
  ctx.fillStyle = '#22c58b'; ctx.fillRect(12, 10, 9, 9);
  ctx.fillText('IRQ (0 WS)', 25, 18);
  ctx.fillStyle = '#38bdf8'; ctx.fillRect(112, 10, 9, 9);
  ctx.fillText('IRQ (2 WS)', 125, 18);
  ctx.fillStyle = '#e87a14'; ctx.fillRect(212, 10, 9, 9);
  ctx.fillText('Polling', 225, 18);

  const startY = 30;
  const rowH = 49;
  const barX = 128;
  const maxBarW = w - barX - 54;

  rows.forEach((r, idx) => {
    const y = startY + idx * rowH;
    ctx.fillStyle = '#8ea398';
    ctx.font = '600 10px "Inter", sans-serif';
    ctx.fillText(r.label, 12, y + 22);

    const bars = [
      { val: r.irq, color: '#22c58b', dy: 2 },
      { val: r.ws2, color: '#38bdf8', dy: 15 },
      { val: r.poll, color: '#e87a14', dy: 28 },
    ];

    bars.forEach((b) => {
      const bw = Math.max(4, (b.val / r.max) * maxBarW);
      ctx.fillStyle = b.color;
      ctx.fillRect(barX, y + b.dy, bw, 9);
      ctx.fillStyle = '#e8f0ec';
      ctx.font = '9.5px "JetBrains Mono", monospace';
      ctx.fillText(`${b.val}${b.unit}`, barX + bw + 6, y + b.dy + 8);
    });
  });

  ctx.restore();
}
