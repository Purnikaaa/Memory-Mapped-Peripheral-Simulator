import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

const BUS_COLORS = {
  ADDR: 0x22c58b,
  DATA: 0xe87a14,
  CTRL: 0x38bdf8,
  IRQ:  0xf43f5e,
};

const NODE_POSITIONS = {
  KEYBOARD:      new THREE.Vector3(-5.6, 0.14, 2.1),
  TIMER:         new THREE.Vector3(-5.6, 0.14, -2.6),
  UART:          new THREE.Vector3(5.3, 0.14, 2.5),
  REGISTER_BANK: new THREE.Vector3(0.0, 0.14, 0.2),
  INTC:          new THREE.Vector3(0.0, 0.14, -3.4),
  CPU:           new THREE.Vector3(5.4, 0.14, -0.8),
};

const CAMERA_PRESETS = {
  iso:  { pos: new THREE.Vector3(0.4, 10.6, 12.2), target: new THREE.Vector3(0, 0.1, -0.2) },
  top:  { pos: new THREE.Vector3(0, 15.2, 0.01),   target: new THREE.Vector3(0, 0, -0.2) },
  cpu:  { pos: new THREE.Vector3(8.8, 5.2, 3.4),    target: new THREE.Vector3(5.2, 0.3, -0.8) },
  regs: { pos: new THREE.Vector3(0.0, 5.2, 5.2),    target: new THREE.Vector3(0.0, 0.3, 0.2) },
  kbd:  { pos: new THREE.Vector3(-6.1, 4.6, 6.2),   target: new THREE.Vector3(-5.6, 0.3, 2.1) },
};

function createOLEDTexture(lines, accent = '#22c58b') {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 160;
  const ctx = canvas.getContext('2d');
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;

  const update = (newLines, newAccent = accent) => {
    ctx.fillStyle = '#060a08';
    ctx.fillRect(0, 0, 512, 160);
    ctx.strokeStyle = 'rgba(255,255,255,0.14)';
    ctx.lineWidth = 3;
    ctx.strokeRect(3, 3, 506, 154);

    ctx.fillStyle = newAccent;
    ctx.font = '700 28px "JetBrains Mono", Consolas, monospace';
    ctx.fillText(newLines[0] || '', 18, 44);

    ctx.fillStyle = '#e5efe9';
    ctx.font = '600 24px "JetBrains Mono", Consolas, monospace';
    ctx.fillText(newLines[1] || '', 18, 92);

    ctx.fillStyle = '#8aa396';
    ctx.font = '500 20px "JetBrains Mono", Consolas, monospace';
    ctx.fillText(newLines[2] || '', 18, 134);
    tex.needsUpdate = true;
  };

  update(lines, accent);
  return { tex, update };
}

function createPCBSilkscreenTexture(maxAnisotropy = 8) {
  const w = 2048;
  const h = 1360;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  // Deep matte dark solder mask
  ctx.fillStyle = '#092016';
  ctx.fillRect(0, 0, w, h);

  // Subtle fiberglass weave & ground-plane copper hatch
  ctx.strokeStyle = 'rgba(26, 92, 62, 0.16)';
  ctx.lineWidth = 1;
  for (let x = 0; x < w; x += 24) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, h);
    ctx.stroke();
  }
  for (let y = 0; y < h; y += 24) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }

  // Board perimeter keep-out silkscreen
  ctx.strokeStyle = 'rgba(220, 238, 228, 0.35)';
  ctx.lineWidth = 4;
  ctx.strokeRect(28, 28, w - 56, h - 56);

  // Convert world (x in [-8.3, 8.3], z in [-5.6, 5.2]) to canvas px
  const toPx = (wx, wz) => [
    ((wx + 8.3) / 16.6) * w,
    ((wz + 5.6) / 10.8) * h,
  ];

  // Draw silkscreen component footprints
  const footprints = [
    { x: 5.4, z: -0.8, bw: 440, bh: 440, ref: 'U1  CPU_CORE_32', sub: 'MMIO MASTER // QFP-64' },
    { x: 0.0, z: 0.2,  bw: 540, bh: 430, ref: 'U2  MMIO_REGFILE', sub: '0x00 - 0x3C SRAM BANK' },
    { x: 0.0, z: -3.4, bw: 410, bh: 250, ref: 'U3  NVIC_INTC', sub: 'PRIORITY: IRQ0 > IRQ1 > IRQ2' },
    { x: -5.6, z: 2.1, bw: 460, bh: 340, ref: 'J1  PS2_KBD_MATRIX', sub: '16B RX FIFO // IRQ1 (0x21)' },
    { x: -5.6, z: -2.6, bw: 340, bh: 320, ref: 'Y1  PIT_OSC_100M', sub: 'TIMER AUTO-RLD // IRQ0 (0x20)' },
    { x: 5.3, z: 2.5,  bw: 350, bh: 240, ref: 'J2  UART_16550', sub: '115200 8N1 // IRQ2 (0x22)' },
  ];

  footprints.forEach((fp) => {
    const [cx, cy] = toPx(fp.x, fp.z);
    ctx.strokeStyle = 'rgba(228, 240, 233, 0.52)';
    ctx.lineWidth = 3;
    ctx.strokeRect(cx - fp.bw / 2, cy - fp.bh / 2, fp.bw, fp.bh);

    // Pin 1 marker
    ctx.fillStyle = '#e87a14';
    ctx.beginPath();
    ctx.arc(cx - fp.bw / 2 + 16, cy - fp.bh / 2 + 16, 7, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = 'rgba(232, 244, 237, 0.85)';
    ctx.font = '700 22px "JetBrains Mono", monospace';
    ctx.fillText(fp.ref, cx - fp.bw / 2, cy - fp.bh / 2 - 14);

    ctx.fillStyle = 'rgba(150, 185, 168, 0.65)';
    ctx.font = '500 16px "JetBrains Mono", monospace';
    ctx.fillText(fp.sub, cx - fp.bw / 2, cy + fp.bh / 2 + 24);
  });

  // Silkscreen Bus Lane Legends
  ctx.fillStyle = 'rgba(34, 197, 139, 0.72)';
  ctx.font = '700 18px "JetBrains Mono", monospace';
  const [bx, by] = toPx(2.85, -0.85);
  ctx.fillText('ADDR[7:0]', bx - 46, by);

  ctx.fillStyle = 'rgba(232, 122, 20, 0.82)';
  ctx.fillText('DATA[7:0]', bx - 46, by + 135);

  ctx.fillStyle = 'rgba(244, 63, 94, 0.75)';
  const [ix, iy] = toPx(2.8, -3.75);
  ctx.fillText('IRQ[2:0] / INTA#', ix - 75, iy);

  // Fiducials & Board Title Block
  ctx.fillStyle = '#d4a038';
  for (const [fx, fz] of [[-7.6, -4.9], [7.6, -4.9], [-7.6, 4.4], [7.6, 4.4]]) {
    const [px, py] = toPx(fx, fz);
    ctx.beginPath();
    ctx.arc(px, py, 20, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#092016';
    ctx.beginPath();
    ctx.arc(px, py, 10, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#d4a038';
  }

  ctx.fillStyle = 'rgba(232, 244, 237, 0.75)';
  ctx.font = '700 24px "JetBrains Mono", monospace';
  ctx.fillText('BUSLAB MMIO-EVAL-BOARD // REV 2.4 // APB PERIPHERAL ARCHITECTURE', 80, h - 52);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = maxAnisotropy;
  return tex;
}

export class HardwareScene3D {
  constructor(canvas, { onKeyPress, onSelectNode, onHoverChange } = {}) {
    this.canvas = canvas;
    this.onKeyPress = onKeyPress || (() => {});
    this.onSelectNode = onSelectNode || (() => {});
    this.onHoverChange = onHoverChange || (() => {});

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x070a09);
    this.scene.fog = new THREE.FogExp2(0x070a09, 0.018);

    this.camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
    this.camera.position.copy(CAMERA_PRESETS.iso.pos);

    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;

    // Realistic studio HDRI environment reflections for metallic pins & heatsinks
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environmentIntensity = 0.65;
    pmrem.dispose();

    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.06;
    this.controls.maxPolarAngle = Math.PI * 0.47;
    this.controls.minDistance = 4.2;
    this.controls.maxDistance = 26;
    this.controls.target.copy(CAMERA_PRESETS.iso.target);

    this.composer = new EffectComposer(this.renderer);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.bloomPass = new UnrealBloomPass(new THREE.Vector2(800, 600), 0.28, 0.25, 0.86);
    this.composer.addPass(this.bloomPass);
    this.composer.addPass(new OutputPass());

    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2(-99, -99);
    this.interactables = [];
    this.keycaps = new Map();
    this.nodeGlowMaterials = new Map();
    this.regBitMeshes = [];
    this.traces = new Map();
    this.packets = [];
    this.autoOrbit = false;
    this.cameraGoal = null;
    this.activeHighlightUntil = 0;
    this.activeNodes = new Set();

    this._setupLights();
    this._buildMotherboard();
    this._buildSMDDetails();
    this._buildCPU();
    this._buildRegisterBank();
    this._buildINTC();
    this._buildKeyboard();
    this._buildTimer();
    this._buildUART();
    this._buildAllTraces();
    this._bindEvents();

    this.resize();
    this._animate();
  }

  _setupLights() {
    this.scene.add(new THREE.AmbientLight(0xd8ebe2, 0.35));
    const keyLight = new THREE.DirectionalLight(0xfffaf0, 1.35);
    keyLight.position.set(8, 14, 9);
    this.scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0x8de8c2, 0.55);
    rimLight.position.set(-10, 8, -8);
    this.scene.add(rimLight);
  }

  _buildMotherboard() {
    // Subtle dark workbench grid
    const grid = new THREE.GridHelper(34, 34, 0x1a3026, 0x0e1813);
    grid.position.y = -0.52;
    this.scene.add(grid);

    // Main PCB body (dark FR-4 core + silkscreen top plane)
    const pcbGeo = new THREE.BoxGeometry(16.6, 0.26, 10.8);
    const pcbSideMat = new THREE.MeshStandardMaterial({ color: 0x0b1f16, roughness: 0.6, metalness: 0.1 });
    const silkTex = createPCBSilkscreenTexture(this.renderer.capabilities.getMaxAnisotropy());
    const pcbTopMat = new THREE.MeshStandardMaterial({
      map: silkTex,
      roughness: 0.55,
      metalness: 0.14,
    });
    const pcb = new THREE.Mesh(pcbGeo, [pcbSideMat, pcbSideMat, pcbTopMat, pcbSideMat, pcbSideMat, pcbSideMat]);
    pcb.position.set(0, -0.18, -0.2);
    this.scene.add(pcb);

    // Gold ENIG edge fingers (bottom edge)
    const fingerMat = new THREE.MeshStandardMaterial({ color: 0xd4a038, metalness: 0.92, roughness: 0.22 });
    for (let i = 0; i < 20; i++) {
      const f = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.04, 0.42), fingerMat);
      f.position.set(-3.2 + i * 0.26, -0.04, 4.98);
      this.scene.add(f);
    }

    // Brass hex standoffs
    const standoffGeo = new THREE.CylinderGeometry(0.18, 0.18, 0.58, 6);
    for (const [sx, sz] of [[-7.6, -4.9], [7.6, -4.9], [-7.6, 4.4], [7.6, 4.4]]) {
      const m = new THREE.Mesh(standoffGeo, fingerMat);
      m.position.set(sx, -0.22, sz);
      this.scene.add(m);
    }
  }

  _buildSMDDetails() {
    // 0603 SMD Decoupling capacitors + Logic Probe Pin Header J3
    const capGeo = new THREE.BoxGeometry(0.18, 0.09, 0.1);
    const capMat = new THREE.MeshStandardMaterial({ color: 0x9c7b4f, roughness: 0.35, metalness: 0.25 });
    const capCoords = [
      [3.7, -2.0], [3.7, -1.7], [3.7, 0.4], [7.0, -2.0], [7.0, 0.4],
      [-2.1, -1.5], [-2.1, -1.2], [2.1, -1.5], [2.1, 1.5],
      [-1.7, -4.2], [1.7, -4.2], [-3.9, 2.9], [-3.9, 3.2],
      [3.8, 3.3], [6.6, 3.3],
    ];
    const caps = new THREE.InstancedMesh(capGeo, capMat, capCoords.length);
    const dummy = new THREE.Object3D();
    capCoords.forEach(([cx, cz], idx) => {
      dummy.position.set(cx, 0.0, cz);
      dummy.updateMatrix();
      caps.setMatrixAt(idx, dummy.matrix);
    });
    this.scene.add(caps);

    // 10-Pin Logic Probe Header J3
    const shroud = new THREE.Mesh(
      new THREE.BoxGeometry(2.4, 0.26, 0.56),
      new THREE.MeshStandardMaterial({ color: 0x161a18, roughness: 0.6 })
    );
    shroud.position.set(5.4, 0.08, 4.45);
    this.scene.add(shroud);

    const pinGeo = new THREE.BoxGeometry(0.05, 0.28, 0.05);
    const goldMat = new THREE.MeshStandardMaterial({ color: 0xd9a73e, metalness: 0.94, roughness: 0.18 });
    for (let i = 0; i < 8; i++) {
      for (let r = 0; r < 2; r++) {
        const p = new THREE.Mesh(pinGeo, goldMat);
        p.position.set(4.5 + i * 0.25, 0.22, 4.35 + r * 0.2);
        this.scene.add(p);
      }
    }
  }

  _addQFPPins(parent, width, depth, countPerSide) {
    const pinGeo = new THREE.BoxGeometry(0.08, 0.08, 0.24);
    const pinMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.92, roughness: 0.2 });
    const total = countPerSide * 4;
    const inst = new THREE.InstancedMesh(pinGeo, pinMat, total);
    const dummy = new THREE.Object3D();
    let idx = 0;
    for (let i = 0; i < countPerSide; i++) {
      const t = (i / (countPerSide - 1) - 0.5) * (width * 0.84);
      // North & South
      dummy.rotation.y = 0;
      dummy.position.set(t, -0.02, -depth / 2 - 0.09);
      dummy.updateMatrix();
      inst.setMatrixAt(idx++, dummy.matrix);
      dummy.position.set(t, -0.02, depth / 2 + 0.09);
      dummy.updateMatrix();
      inst.setMatrixAt(idx++, dummy.matrix);
    }
    for (let i = 0; i < countPerSide; i++) {
      const t = (i / (countPerSide - 1) - 0.5) * (depth * 0.84);
      // West & East
      dummy.rotation.y = Math.PI / 2;
      dummy.position.set(-width / 2 - 0.09, -0.02, t);
      dummy.updateMatrix();
      inst.setMatrixAt(idx++, dummy.matrix);
      dummy.position.set(width / 2 + 0.09, -0.02, t);
      dummy.updateMatrix();
      inst.setMatrixAt(idx++, dummy.matrix);
    }
    parent.add(inst);
  }

  _addFlushOLED(parent, lines, accent, pos, size = [2.2, 0.7]) {
    const oled = createOLEDTexture(lines, accent);
    const screen = new THREE.Mesh(
      new THREE.PlaneGeometry(size[0], size[1]),
      new THREE.MeshBasicMaterial({ map: oled.tex })
    );
    screen.rotation.x = -Math.PI / 2;
    screen.position.set(pos[0], pos[1], pos[2]);
    parent.add(screen);
    return oled;
  }

  _registerInteractive(mesh, nodeId, title, subtitle) {
    mesh.userData = { ...mesh.userData, nodeId, title, subtitle };
    this.interactables.push(mesh);
  }

  _buildCPU() {
    const g = new THREE.Group();
    g.position.copy(NODE_POSITIONS.CPU);

    const pkg = new THREE.Mesh(
      new THREE.BoxGeometry(2.7, 0.22, 2.7),
      new THREE.MeshStandardMaterial({ color: 0x181c1a, roughness: 0.45, metalness: 0.15 })
    );
    g.add(pkg);
    this._addQFPPins(g, 2.7, 2.7, 12);
    this._registerInteractive(pkg, 'CPU', 'U1: CPU CORE (MMIO Master)', 'Fetches ISR, saves context, drives ADDR/DATA bus');

    // Brushed aluminum IHS & fin stack
    const ihsMat = new THREE.MeshStandardMaterial({ color: 0x2a3330, metalness: 0.88, roughness: 0.25 });
    const ihs = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.18, 1.9), ihsMat);
    ihs.position.y = 0.18;
    g.add(ihs);

    for (let i = -3; i <= 3; i++) {
      const fin = new THREE.Mesh(new THREE.BoxGeometry(1.75, 0.28, 0.06), ihsMat);
      fin.position.set(0, 0.41, i * 0.24);
      g.add(fin);
    }

    // Active Die Status LED Bar
    const dieLedMat = new THREE.MeshStandardMaterial({
      color: 0x22c58b,
      emissive: 0x22c58b,
      emissiveIntensity: 0.35,
    });
    const dieLed = new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.06, 0.1), dieLedMat);
    dieLed.position.set(0, 0.15, 1.12);
    g.add(dieLed);

    this.cpuLabel = this._addFlushOLED(g, ['U1 CPU [IRQ]', 'STATE: IDLE', 'R0:0x00 PC:0x1000'], '#e87a14', [0, 0.02, 2.02], [2.6, 0.82]);
    this.nodeGlowMaterials.set('CPU', [dieLedMat]);
    this.scene.add(g);
  }

  _buildRegisterBank() {
    const g = new THREE.Group();
    g.position.copy(NODE_POSITIONS.REGISTER_BANK);

    const carrier = new THREE.Mesh(
      new THREE.BoxGeometry(3.8, 0.2, 3.1),
      new THREE.MeshStandardMaterial({ color: 0x151b18, roughness: 0.45, metalness: 0.2 })
    );
    g.add(carrier);
    this._addQFPPins(g, 3.8, 3.1, 14);
    this._registerInteractive(carrier, 'REGISTER_BANK', 'U2: MMIO REGISTER BANK', '16x8-bit Memory-Mapped I/O Register Array (0x00-0x3C)');

    const bayNames = ['0x00 DATA', '0x04 STAT', '0x08 CTRL', '0x0C IRQ'];
    this.regBitMeshes = [];
    for (let r = 0; r < 4; r++) {
      const z = -1.0 + r * 0.66;
      const bay = new THREE.Mesh(
        new THREE.BoxGeometry(3.3, 0.16, 0.42),
        new THREE.MeshStandardMaterial({ color: 0x1c2621, metalness: 0.4, roughness: 0.4 })
      );
      bay.position.set(0, 0.16, z);
      g.add(bay);
      this._registerInteractive(bay, 'REGISTER_BANK', `MMIO ${bayNames[r]}`, '3D Bitfield LED Array (MSB..LSB)');

      const rowBits = [];
      for (let b = 7; b >= 0; b--) {
        const bitMat = new THREE.MeshStandardMaterial({
          color: 0x123828,
          emissive: 0x123828,
          emissiveIntensity: 0.15,
          roughness: 0.2,
        });
        const led = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.1, 0.22), bitMat);
        led.position.set((7 - b - 3.5) * 0.39, 0.27, z);
        g.add(led);
        rowBits.push(bitMat);
      }
      this.regBitMeshes.push(rowBits);
    }

    this.regLabel = this._addFlushOLED(g, ['U2 REGFILE 0x00-0x3C', 'D:0x00 S:0x10', 'C:0x0b I:0x00'], '#22c58b', [0, 0.02, 2.08], [3.2, 0.88]);
    this.nodeGlowMaterials.set('REGISTER_BANK', []);
    this.scene.add(g);
  }

  _buildINTC() {
    const g = new THREE.Group();
    g.position.copy(NODE_POSITIONS.INTC);

    const body = new THREE.Mesh(
      new THREE.BoxGeometry(2.8, 0.22, 1.55),
      new THREE.MeshStandardMaterial({ color: 0x171b19, roughness: 0.45, metalness: 0.2 })
    );
    g.add(body);
    this._addQFPPins(g, 2.8, 1.55, 8);
    this._registerInteractive(body, 'INTC', 'U3: NVIC INTERRUPT CONTROLLER', 'Priority Arbitration: Timer(0) > Keyboard(1) > UART(2)');

    this.intcTowers = [];
    for (let i = 0; i < 3; i++) {
      const mat = new THREE.MeshStandardMaterial({
        color: 0x262a28,
        emissive: 0xf43f5e,
        emissiveIntensity: 0.1,
      });
      const lightPipe = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.12, 0.45), mat);
      lightPipe.position.set(-0.7 + i * 0.7, 0.16, 0.1);
      g.add(lightPipe);
      this.intcTowers.push(mat);
    }

    this.intcBeaconMat = new THREE.MeshStandardMaterial({
      color: 0xf43f5e,
      emissive: 0xf43f5e,
      emissiveIntensity: 0.1,
    });
    const intaBar = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.08, 0.12), this.intcBeaconMat);
    intaBar.position.set(0, 0.15, -0.45);
    g.add(intaBar);

    this.intcLabel = this._addFlushOLED(g, ['U3 NVIC', 'IPR:0x00 IER:0x87', 'ACTIVE: NONE'], '#f43f5e', [0, 0.02, 1.25], [2.5, 0.75]);
    this.nodeGlowMaterials.set('INTC', [this.intcBeaconMat]);
    this.scene.add(g);
  }

  _buildKeyboard() {
    const g = new THREE.Group();
    g.position.copy(NODE_POSITIONS.KEYBOARD);

    const plate = new THREE.Mesh(
      new THREE.BoxGeometry(3.25, 0.18, 2.35),
      new THREE.MeshStandardMaterial({ color: 0x1c2420, metalness: 0.75, roughness: 0.3 })
    );
    g.add(plate);
    this._registerInteractive(plate, 'KEYBOARD', 'J1: KEYBOARD MATRIX (IRQ1)', 'Click any 3D mechanical keycap to fire IRQ1');

    const rows = [
      ['1', '2', '3', '4'],
      ['Q', 'W', 'E', 'R'],
      ['A', 'S', 'D', 'F'],
    ];

    rows.forEach((row, rIdx) => {
      row.forEach((ch, cIdx) => {
        const x = (cIdx - 1.5) * 0.72;
        const z = (rIdx - 1) * 0.64;

        // Translucent switch housing
        const housing = new THREE.Mesh(
          new THREE.BoxGeometry(0.56, 0.12, 0.52),
          new THREE.MeshStandardMaterial({ color: 0x10281d, roughness: 0.3 })
        );
        housing.position.set(x, 0.14, z);
        g.add(housing);

        const keyMat = new THREE.MeshStandardMaterial({
          color: 0x202b26,
          emissive: 0x22c58b,
          emissiveIntensity: 0.06,
          roughness: 0.38,
          metalness: 0.15,
        });

        // Sculpted tapered keycap
        const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.34, 0.2, 4), keyMat);
        cap.rotation.y = Math.PI / 4;
        const baseY = 0.28;
        cap.position.set(x, baseY, z);

        // Top key legend
        const kCanvas = document.createElement('canvas');
        kCanvas.width = 64;
        kCanvas.height = 64;
        const kCtx = kCanvas.getContext('2d');
        kCtx.fillStyle = '#202b26';
        kCtx.fillRect(0, 0, 64, 64);
        kCtx.fillStyle = '#e5efe9';
        kCtx.font = 'bold 34px "JetBrains Mono", monospace';
        kCtx.textAlign = 'center';
        kCtx.textBaseline = 'middle';
        kCtx.fillText(ch, 32, 34);
        const kTex = new THREE.CanvasTexture(kCanvas);
        kTex.colorSpace = THREE.SRGBColorSpace;
        const decal = new THREE.Mesh(
          new THREE.PlaneGeometry(0.28, 0.28),
          new THREE.MeshBasicMaterial({ map: kTex })
        );
        decal.rotation.x = -Math.PI / 2;
        decal.rotation.z = -Math.PI / 4;
        decal.position.y = 0.105;
        cap.add(decal);

        cap.userData = {
          type: 'keycap',
          key: ch,
          baseY,
          targetY: baseY,
          mat: keyMat,
          nodeId: 'KEYBOARD',
          title: `Key '${ch}' (ASCII ${ch.charCodeAt(0)})`,
          subtitle: 'Click to depress switch & assert IRQ1',
        };
        this.interactables.push(cap);
        this.keycaps.set(ch, cap);
        g.add(cap);
      });
    });

    this.kbdLabel = this._addFlushOLED(g, ['J1 KBD (IRQ1)', 'LAST: NONE', 'FIFO: 0/16'], '#22c58b', [0, 0.02, 1.62], [2.6, 0.78]);
    this.nodeGlowMaterials.set('KEYBOARD', []);
    this.scene.add(g);
  }

  _buildTimer() {
    const g = new THREE.Group();
    g.position.copy(NODE_POSITIONS.TIMER);

    const base = new THREE.Mesh(
      new THREE.BoxGeometry(2.2, 0.16, 2.1),
      new THREE.MeshStandardMaterial({ color: 0x161c19, roughness: 0.45 })
    );
    g.add(base);
    this._registerInteractive(base, 'TIMER', 'Y1: INTERVAL TIMER (IRQ0)', '100MHz Crystal PIT (Highest Priority Vector 0x20)');

    // Brushed metal HC-49 oscillator can
    const can = new THREE.Mesh(
      new THREE.CylinderGeometry(0.58, 0.62, 0.34, 24),
      new THREE.MeshStandardMaterial({ color: 0xc4ced4, metalness: 0.94, roughness: 0.16 })
    );
    can.position.y = 0.24;
    g.add(can);

    this.timerRingMat = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x38bdf8,
      emissiveIntensity: 0.4,
    });
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.76, 0.04, 10, 36), this.timerRingMat);
    ring.rotation.x = Math.PI / 2;
    ring.position.y = 0.16;
    g.add(ring);
    this.timerRing = ring;

    this.timerLabel = this._addFlushOLED(g, ['Y1 PIT (IRQ0)', 'CNT:4 RLD:4', 'TIMEOUTS: 0'], '#38bdf8', [0, 0.02, 1.52], [2.2, 0.72]);
    this.nodeGlowMaterials.set('TIMER', [this.timerRingMat]);
    this.scene.add(g);
  }

  _buildUART() {
    const g = new THREE.Group();
    g.position.copy(NODE_POSITIONS.UART);

    const chip = new THREE.Mesh(
      new THREE.BoxGeometry(2.3, 0.22, 1.55),
      new THREE.MeshStandardMaterial({ color: 0x181c1a, roughness: 0.45 })
    );
    g.add(chip);
    this._addQFPPins(g, 2.3, 1.55, 7);
    this._registerInteractive(chip, 'UART', 'J2: UART-16550 (IRQ2)', '115200 Baud Serial RX/TX Interface (Vector 0x22)');

    // Shielded metal connector
    const shield = new THREE.Mesh(
      new THREE.BoxGeometry(1.15, 0.28, 0.56),
      new THREE.MeshStandardMaterial({ color: 0xb8c4cc, metalness: 0.9, roughness: 0.2 })
    );
    shield.position.set(0, 0.16, 0.76);
    g.add(shield);

    this.uartLedMat = new THREE.MeshStandardMaterial({
      color: 0xe87a14,
      emissive: 0xe87a14,
      emissiveIntensity: 0.25,
    });
    const led = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.08, 0.12), this.uartLedMat);
    led.position.set(0.7, 0.16, 0.5);
    g.add(led);

    this.uartLabel = this._addFlushOLED(g, ['J2 UART (IRQ2)', 'LAST: NONE', '115200 8N1'], '#e87a14', [0, 0.02, 1.48], [2.3, 0.72]);
    this.nodeGlowMaterials.set('UART', [this.uartLedMat]);
    this.scene.add(g);
  }

  _addTrace(key, points, busType) {
    const curve = new THREE.CatmullRomCurve3(points, false, 'catmullrom', 0.03);
    const geo = new THREE.TubeGeometry(curve, 36, 0.036, 8, false);
    const color = BUS_COLORS[busType] || 0x22c58b;
    const mat = new THREE.MeshStandardMaterial({
      color,
      emissive: color,
      emissiveIntensity: 0.2,
      metalness: 0.7,
      roughness: 0.25,
    });
    this.scene.add(new THREE.Mesh(geo, mat));

    // Copper via pads at intermediate bends
    const viaGeo = new THREE.CylinderGeometry(0.08, 0.08, 0.03, 12);
    const viaMat = new THREE.MeshStandardMaterial({ color: 0xd4a038, metalness: 0.9, roughness: 0.2 });
    for (let i = 1; i < points.length - 1; i++) {
      const via = new THREE.Mesh(viaGeo, viaMat);
      via.position.set(points[i].x, -0.04, points[i].z);
      this.scene.add(via);
    }

    this.traces.set(key, { curve, mat, busType });
  }

  _buildAllTraces() {
    const y = -0.03;
    this._addTrace('KEYBOARD->REGISTER_BANK:DATA', [
      new THREE.Vector3(-4.0, y, 2.0),
      new THREE.Vector3(-2.6, y, 2.0),
      new THREE.Vector3(-2.2, y, 0.6),
      new THREE.Vector3(-1.9, y, 0.6),
    ], 'DATA');

    this._addTrace('TIMER->REGISTER_BANK:DATA', [
      new THREE.Vector3(-4.4, y, -2.4),
      new THREE.Vector3(-3.0, y, -2.4),
      new THREE.Vector3(-2.4, y, -0.4),
      new THREE.Vector3(-1.9, y, -0.4),
    ], 'DATA');

    this._addTrace('UART->REGISTER_BANK:DATA', [
      new THREE.Vector3(4.0, y, 2.5),
      new THREE.Vector3(2.8, y, 2.5),
      new THREE.Vector3(2.3, y, 0.8),
      new THREE.Vector3(1.9, y, 0.8),
    ], 'DATA');

    this._addTrace('REGISTER_BANK->UART:DATA', [
      new THREE.Vector3(1.9, y, 1.1),
      new THREE.Vector3(2.5, y, 1.1),
      new THREE.Vector3(3.1, y, 2.2),
      new THREE.Vector3(4.0, y, 2.2),
    ], 'DATA');

    // IRQ Lines to INTC
    this._addTrace('KEYBOARD->INTC:IRQ', [
      new THREE.Vector3(-4.2, y, 1.1),
      new THREE.Vector3(-3.3, y, -1.8),
      new THREE.Vector3(-1.4, y, -3.2),
    ], 'IRQ');

    this._addTrace('TIMER->INTC:IRQ', [
      new THREE.Vector3(-4.4, y, -2.9),
      new THREE.Vector3(-2.6, y, -3.4),
      new THREE.Vector3(-1.4, y, -3.4),
    ], 'IRQ');

    this._addTrace('UART->INTC:IRQ', [
      new THREE.Vector3(4.0, y, 1.8),
      new THREE.Vector3(2.9, y, -2.4),
      new THREE.Vector3(1.4, y, -3.2),
    ], 'IRQ');

    this._addTrace('INTC->REGISTER_BANK:CTRL', [
      new THREE.Vector3(0, y, -2.6),
      new THREE.Vector3(0, y, -1.5),
    ], 'CTRL');

    this._addTrace('INTC->CPU:IRQ', [
      new THREE.Vector3(1.4, y, -3.5),
      new THREE.Vector3(3.6, y, -3.5),
      new THREE.Vector3(4.8, y, -2.1),
    ], 'IRQ');

    this._addTrace('CPU->INTC:CTRL', [
      new THREE.Vector3(4.3, y, -1.8),
      new THREE.Vector3(3.2, y, -3.0),
      new THREE.Vector3(1.4, y, -3.0),
    ], 'CTRL');

    // Parallel CPU <-> REGISTER_BANK bus
    this._addTrace('CPU->REGISTER_BANK:ADDR', [
      new THREE.Vector3(3.9, y, -0.5),
      new THREE.Vector3(1.9, y, -0.5),
    ], 'ADDR');

    this._addTrace('REGISTER_BANK->CPU:DATA', [
      new THREE.Vector3(1.9, y, 0.0),
      new THREE.Vector3(3.9, y, 0.0),
    ], 'DATA');

    this._addTrace('CPU->REGISTER_BANK:DATA', [
      new THREE.Vector3(3.9, y, 0.35),
      new THREE.Vector3(1.9, y, 0.35),
    ], 'DATA');

    this._addTrace('CPU->REGISTER_BANK:CTRL', [
      new THREE.Vector3(3.9, y, 0.7),
      new THREE.Vector3(1.9, y, 0.7),
    ], 'CTRL');
  }

  _bindEvents() {
    window.addEventListener('resize', () => this.resize());

    this.canvas.addEventListener('pointermove', (e) => {
      const rect = this.canvas.getBoundingClientRect();
      this.pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      this.pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

      this.raycaster.setFromCamera(this.pointer, this.camera);
      const hits = this.raycaster.intersectObjects(this.interactables, false);
      if (hits.length > 0) {
        const hit = hits[0].object;
        this.canvas.style.cursor = 'pointer';
        this.onHoverChange({
          visible: true,
          x: e.clientX - rect.left + 14,
          y: e.clientY - rect.top - 10,
          title: hit.userData.title,
          subtitle: hit.userData.subtitle,
        });
      } else {
        this.canvas.style.cursor = 'grab';
        this.onHoverChange({ visible: false });
      }
    });

    this.canvas.addEventListener('click', (e) => {
      const rect = this.canvas.getBoundingClientRect();
      this.pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      this.pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      this.raycaster.setFromCamera(this.pointer, this.camera);
      const hits = this.raycaster.intersectObjects(this.interactables, false);
      if (hits.length > 0) {
        const hit = hits[0].object;
        if (hit.userData.type === 'keycap') {
          this.animateKeycap(hit.userData.key);
          this.onKeyPress(hit.userData.key);
        }
        if (hit.userData.nodeId) {
          this.onSelectNode(hit.userData.nodeId, hit.userData.title);
        }
      }
    });
  }

  animateKeycap(ch) {
    const upper = String(ch).toUpperCase();
    const cap = this.keycaps.get(upper);
    if (!cap) return;
    cap.userData.targetY = cap.userData.baseY - 0.11;
    cap.userData.mat.emissive.setHex(0xe87a14);
    cap.userData.mat.emissiveIntensity = 1.4;
    setTimeout(() => {
      cap.userData.targetY = cap.userData.baseY;
      cap.userData.mat.emissive.setHex(0x22c58b);
      cap.userData.mat.emissiveIntensity = 0.06;
    }, 180);
  }

  setCameraPreset(presetName) {
    const p = CAMERA_PRESETS[presetName];
    if (!p) return;
    this.cameraGoal = { pos: p.pos.clone(), target: p.target.clone() };
  }

  setAutoOrbit(enabled) {
    this.autoOrbit = enabled;
    this.controls.autoRotate = enabled;
    this.controls.autoRotateSpeed = 0.9;
  }

  spawnPulse(fromNode, toNode, busType = 'DATA') {
    const key = `${fromNode}->${toNode}:${busType}`;
    const trace = this.traces.get(key);
    if (!trace) return;

    const color = BUS_COLORS[busType] || 0xe87a14;
    const capsule = new THREE.Mesh(
      new THREE.CapsuleGeometry(0.065, 0.28, 4, 8),
      new THREE.MeshBasicMaterial({ color })
    );
    this.scene.add(capsule);
    this.packets.push({ mesh: capsule, trace, progress: 0, speed: 2.4 });
  }

  playStageFrame(frame) {
    if (!frame) return;
    this.activeNodes = new Set(frame.active_components || []);
    this.activeHighlightUntil = performance.now() + 850;
    for (const p of frame.pulses || []) {
      this.spawnPulse(p.from, p.to, p.bus);
    }
  }

  updateHardwareState(snapshot) {
    if (!snapshot) return;

    const regs = snapshot.registers || [];
    for (let r = 0; r < 4 && r < regs.length; r++) {
      const bits = regs[r].bits || [];
      for (let b = 0; b < 8 && b < bits.length; b++) {
        const mat = this.regBitMeshes[r]?.[b];
        if (!mat) continue;
        if (bits[b].value === 1) {
          mat.color.setHex(0xe87a14);
          mat.emissive.setHex(0xe87a14);
          mat.emissiveIntensity = 1.45;
        } else {
          mat.color.setHex(0x123828);
          mat.emissive.setHex(0x123828);
          mat.emissiveIntensity = 0.12;
        }
      }
    }

    const cpu = snapshot.cpu;
    this.cpuLabel.update([
      `U1 CPU [${cpu.mode === 'POLLING' ? 'POLL' : 'IRQ'}]`,
      `STATE: ${cpu.state}`,
      `R0:${cpu.r0_hex} PC:${cpu.pc}`,
    ]);

    if (regs.length >= 4) {
      this.regLabel.update([
        'U2 REGFILE 0x00-0x3C',
        `D:${regs[0].hex} S:${regs[1].hex}`,
        `C:${regs[2].hex} I:${regs[3].hex}`,
      ]);
    }

    const intc = snapshot.interrupts;
    this.intcLabel.update([
      `U3 NVIC [NEST:${cpu.nesting_depth}]`,
      `IPR:0x${intc.pending_mask.toString(16).padStart(2, '0')} CNT:${intc.interrupt_count}`,
      `ACT:${intc.active_channel || 'NONE'}`,
    ]);

    const hasPending = intc.pending_mask !== 0 || intc.active_irq !== null;
    this.intcBeaconMat.emissiveIntensity = hasPending ? 1.8 : 0.1;
    this.intcTowers.forEach((mat, idx) => {
      const bitOn = (intc.pending_mask & (1 << idx)) !== 0 || intc.active_irq === idx;
      mat.emissiveIntensity = bitOn ? 1.5 : 0.08;
    });

    const kbd = snapshot.peripherals.keyboard;
    this.kbdLabel.update([
      `J1 KBD (${kbd.connected ? 'ON' : 'OFF'})`,
      `LAST:${snapshot.last_key} EVT:${kbd.event_count}`,
      `FIFO:${kbd.fifo_depth}/${kbd.fifo_capacity} OVR:${kbd.overrun_count}`,
    ]);

    const tmr = snapshot.peripherals.timer;
    this.timerLabel.update([
      'Y1 PIT (IRQ0)',
      `CNT:${tmr.counter} RLD:${tmr.reload_value}`,
      `TIMEOUTS: ${tmr.timeout_count}`,
    ]);

    const uart = snapshot.peripherals.uart;
    this.uartLabel.update([
      'J2 UART (IRQ2)',
      `LAST:${snapshot.last_uart} RX:${uart.rx_count}`,
      `115200 8N1`,
    ]);
  }

  resize() {
    const parent = this.canvas.parentElement;
    if (!parent) return;
    const w = parent.clientWidth || 800;
    const h = parent.clientHeight || 600;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h, false);
    this.composer.setSize(w, h);
    this.bloomPass.setSize(w, h);
  }

  _animate() {
    requestAnimationFrame(() => this._animate());
    const now = performance.now();
    const dt = 0.016;

    if (this.cameraGoal) {
      this.camera.position.lerp(this.cameraGoal.pos, 0.08);
      this.controls.target.lerp(this.cameraGoal.target, 0.08);
      if (this.camera.position.distanceTo(this.cameraGoal.pos) < 0.05) {
        this.cameraGoal = null;
      }
    }

    this.keycaps.forEach((cap) => {
      cap.position.y += (cap.userData.targetY - cap.position.y) * 0.35;
    });

    const highlighting = now < this.activeHighlightUntil;
    this.nodeGlowMaterials.forEach((mats, nodeId) => {
      const isActive = highlighting && this.activeNodes.has(nodeId);
      mats.forEach((m) => {
        const target = isActive ? 1.15 : 0.22;
        m.emissiveIntensity += (target - m.emissiveIntensity) * 0.2;
      });
    });

    const up = new THREE.Vector3(0, 1, 0);
    for (let i = this.packets.length - 1; i >= 0; i--) {
      const pkt = this.packets[i];
      pkt.progress += dt * pkt.speed;
      if (pkt.progress >= 1) {
        this.scene.remove(pkt.mesh);
        pkt.mesh.geometry.dispose();
        pkt.mesh.material.dispose();
        pkt.trace.mat.emissiveIntensity = 0.2;
        this.packets.splice(i, 1);
      } else {
        const pt = pkt.trace.curve.getPointAt(pkt.progress);
        const tangent = pkt.trace.curve.getTangentAt(pkt.progress).normalize();
        pkt.mesh.position.copy(pt);
        pkt.mesh.quaternion.setFromUnitVectors(up, tangent);
        pkt.trace.mat.emissiveIntensity = 1.15;
      }
    }

    this.controls.update();
    this.composer.render();
  }
}
