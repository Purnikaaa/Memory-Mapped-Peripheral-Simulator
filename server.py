"""FastAPI Backend Server for the 3D Memory-Mapped Peripheral Simulator."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from analytics import run_comparative_benchmark, run_verification_suite
from simulation import PeripheralSimulation

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="BusLab MMIO | Memory-Mapped Peripheral & Interrupt Simulator",
    version="2.4.0",
)


@app.middleware("http")
async def no_cache_static(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/") or request.url.path == "/":
        response.headers["Cache-Control"] = "no-store, must-revalidate"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

sim = PeripheralSimulation()


class KeyRequest(BaseModel):
    key: str = Field(..., min_length=1, max_length=16)


class UartRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=32)


class ControlRequest(BaseModel):
    mode: Optional[str] = None
    global_irq: Optional[bool] = None
    keyboard_connected: Optional[bool] = None
    step_mode: Optional[bool] = None
    echo_to_uart: Optional[bool] = None
    wait_states: Optional[int] = Field(default=None, ge=0, le=3)
    channel_irq: Optional[Dict[str, bool]] = None
    timer_reload: Optional[int] = None


class RegisterWriteRequest(BaseModel):
    address: int
    value: int = Field(..., ge=0, le=255)


class RegisterReadRequest(BaseModel):
    address: int


def _wrap_response(frames: Optional[List[Dict[str, Any]]] = None, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = sim.snapshot()
    data["frames"] = frames or ([data["last_stage"]] if data["last_stage"]["stage"] != "IDLE" else [])
    if extra:
        data["extra"] = extra
    return data


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/state")
async def get_state() -> Dict[str, Any]:
    return _wrap_response([])


@app.post("/api/reset")
async def reset_sim() -> Dict[str, Any]:
    sim.reset()
    return _wrap_response([])


@app.post("/api/key")
async def press_key(req: KeyRequest) -> Dict[str, Any]:
    frames: List[Dict[str, Any]] = []
    for ch in req.key[:8]:
        code = sim.keyboard.press_key(ch, verbose=False)
        if code is None:
            sim._log_event("ERROR", f"Keyboard rejected '{ch}' (disconnected or invalid)")
            continue
        sim.last_key = ch
        preempt = sim.interrupts.active_irq is not None and 1 < sim.interrupts.active_irq
        sim._enqueue_peripheral_pipeline("Keyboard", code, f"'{ch}'", preempt=preempt)
        if sim.step_mode:
            frame = sim.execute_micro_op()
            if frame:
                frames.append(frame)
            break
        else:
            frames.extend(sim.drain_pipeline())
    return _wrap_response(frames)


@app.post("/api/timer/tick")
async def timer_tick(force_timeout: bool = True) -> Dict[str, Any]:
    if force_timeout:
        sim.timer.counter = 1
    expired = sim.timer.tick()
    frames: List[Dict[str, Any]] = []
    if expired:
        val = sim.timer.timeout_count & 0xFF
        preempt = sim.interrupts.active_irq is not None
        sim._enqueue_peripheral_pipeline("Timer", val, f"Tick#{sim.timer.timeout_count}", preempt=preempt)
        if sim.step_mode:
            frame = sim.execute_micro_op()
            if frame:
                frames.append(frame)
        else:
            frames.extend(sim.drain_pipeline())
    else:
        sim.cycle += 1
        sim.cpu.total_cycles += 1
        sim.memory.set_cycle(sim.cycle)
        sim._log_event("TIMER", f"Timer counter decremented -> {sim.timer.counter}")
    return _wrap_response(frames)


@app.post("/api/uart")
async def uart_send(req: UartRequest) -> Dict[str, Any]:
    frames: List[Dict[str, Any]] = []
    for ch in req.text[:6]:
        code = ord(ch) & 0xFF
        if sim.uart.receive_byte(code):
            sim.last_uart = ch
            sim._enqueue_peripheral_pipeline("UART", code, f"UART '{ch}'")
    if sim.step_mode:
        frame = sim.execute_micro_op()
        if frame:
            frames.append(frame)
    else:
        frames.extend(sim.drain_pipeline())
    return _wrap_response(frames)


@app.post("/api/step")
async def step_clock() -> Dict[str, Any]:
    snap = sim.step_cycle()
    return _wrap_response([snap["last_stage"]])


@app.post("/api/control")
async def update_control(req: ControlRequest) -> Dict[str, Any]:
    if req.mode is not None:
        sim.set_mode(req.mode)
    if req.global_irq is not None:
        sim.set_global_irq(req.global_irq)
    if req.keyboard_connected is not None:
        sim.set_keyboard_connected(req.keyboard_connected)
    if req.step_mode is not None:
        sim.step_mode = req.step_mode
        sim._log_event("MODE", f"Clock Stepping Mode {'ENABLED' if req.step_mode else 'DISABLED'}")
    if req.echo_to_uart is not None:
        sim.echo_to_uart = req.echo_to_uart
        sim._log_event("ISR", f"Keyboard->UART Echo {'ENABLED' if req.echo_to_uart else 'DISABLED'}")
    if req.wait_states is not None:
        sim.set_wait_states(req.wait_states)
    if req.channel_irq:
        for ch_id_str, enabled in req.channel_irq.items():
            sim.set_channel_irq(int(ch_id_str), bool(enabled))
    if req.timer_reload is not None:
        sim.timer.set_reload(req.timer_reload)
        sim._sync_status_registers()
    return _wrap_response([])


@app.post("/api/register/write")
async def write_register(req: RegisterWriteRequest) -> Dict[str, Any]:
    try:
        sim.cpu_write_mmio(req.address, req.value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _wrap_response([sim.last_stage])


@app.post("/api/register/read")
async def read_register(req: RegisterReadRequest) -> Dict[str, Any]:
    try:
        sim.cpu_read_mmio(req.address)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _wrap_response([sim.last_stage])


@app.post("/api/scenario/{scenario_id}")
async def run_scenario(scenario_id: str) -> Dict[str, Any]:
    try:
        result = sim.run_scenario(scenario_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _wrap_response([sim.last_stage], extra=result)


@app.get("/api/benchmark")
async def benchmark(idle_ticks: int = 30, events: int = 6) -> Dict[str, Any]:
    return run_comparative_benchmark(idle_ticks=idle_ticks, event_count=events)


@app.get("/api/tests")
async def run_tests() -> Dict[str, Any]:
    return run_verification_suite()


@app.get("/api/export")
async def export_report() -> JSONResponse:
    report = {
        "project": "Memory-Mapped Peripheral Interrupt and Register Simulator",
        "state": sim.snapshot(),
        "benchmark": run_comparative_benchmark(),
        "verification": run_verification_suite(),
    }
    return JSONResponse(
        content=report,
        headers={"Content-Disposition": 'attachment; filename="mmio_simulation_report.json"'},
    )


@app.get("/api/export/csv")
async def export_csv() -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Cycle", "Master", "Operation", "Address", "Register", "Value_Hex", "Value_Dec", "Binary"])
    for tx in sim.memory.bus_log:
        writer.writerow([
            tx.cycle,
            tx.master,
            tx.op,
            f"{tx.address:#04x}",
            tx.register_name,
            f"{tx.value:#04x}",
            tx.value,
            f"{tx.value:08b}",
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="mmio_bus_trace.csv"'},
    )
