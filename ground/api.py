"""API de la estación terrena: REST para consultar y comandar, WebSocket para tiempo real.

Fuente de datos por variable de entorno GROUND_PORT:
  - "sim" (por defecto): satélite simulado
  - "/dev/ttyACM0" (o el que sea): placa real por puerto serie
"""

import asyncio
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ground.explain import explain_frame
from ground.frame import Ack
from serial.tools import list_ports

from ground.live import ARDUINO_VIDS, open_link
from ground.station import GroundStation
from ground.stream import RAW_LOG_SIZE


PANEL = Path(__file__).parent / "static" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # al arrancar el servidor: abrir el enlace y empezar a recibir
    app.state.source = os.environ.get("GROUND_PORT", "sim")
    app.state.station = make_station(app.state.source)
    app.state.station.start()
    yield
    # al apagar el servidor: cerrar el enlace
    app.state.station.stop()


def make_station(source: str) -> GroundStation:
    """Abre el enlace y arma la estación, que sabe reabrirlo sola si se cae."""
    return GroundStation(open_link(source), reopen=lambda: open_link(source))


app = FastAPI(title="Satellite Ground Station", lifespan=lifespan)


class CommandRequest(BaseModel):
    command: str


class SourceRequest(BaseModel):
    source: str  # "sim" o un puerto serie, por ejemplo "/dev/ttyACM0"


def station() -> GroundStation:
    return app.state.station


@app.get("/")
def panel():
    return FileResponse(PANEL)


@app.get("/api/status")
def get_status():
    s = station()
    return {
        "source": app.state.source,
        "device": getattr(s.link, "port", None),  # el puerto real (útil con "auto")
        "reconnects": s.reconnects,
        "link_ok": s.link_ok,
        "frames_received": s.frames_received,
        "lost_frames": s.lost_frames,
        "crc_errors": s.reader.errors,
    }


@app.get("/api/telemetry/latest")
def get_latest():
    latest = station().latest
    if latest is None:
        raise HTTPException(status_code=404, detail="no telemetry received yet")
    return asdict(latest)


@app.get("/api/telemetry/history")
def get_history(limit: int = 60):
    return [asdict(t) for t in list(station().history)[-limit:]]


@app.get("/api/frames/raw")
def get_raw_frames(limit: int = Query(default=8, ge=1, le=RAW_LOG_SIZE)):
    """Últimas tramas recibidas (telemetría, ACK y NAK) en hexadecimal y explicadas campo por campo."""
    newest_first = list(station().reader.raw_log)[::-1][:limit]
    return [{"id": r.id, "received_at": r.received_at, **explain_frame(r.data)} for r in newest_first]


@app.post("/api/commands")
async def post_command(req: CommandRequest):
    # send_command bloquea hasta el ACK/NAK: lo corremos en un hilo para no frenar el servidor
    reply = await asyncio.to_thread(station().send_command, req.command)
    if reply is None:
        raise HTTPException(status_code=504, detail="no reply from satellite")
    if isinstance(reply, Ack):
        return {"result": "ACK", "command": reply.command}
    return {"result": "NAK", "reason": reply.reason}


@app.post("/api/source")
def set_source(req: SourceRequest):
    """Cambia la fuente de datos en caliente: simulador o placa."""
    try:
        new_station = make_station(req.source)  # primero abrir la nueva: si falla, la vieja sigue andando
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"cannot open {req.source}: {exc}")
    station().stop()
    app.state.station = new_station
    app.state.station.start()
    app.state.source = req.source
    return {"source": req.source}


@app.get("/api/ports")
def get_ports():
    """Puertos serie disponibles en esta máquina, marcando cuáles parecen una placa Arduino."""
    return [
        {"device": p.device, "description": p.description, "is_arduino": p.vid in ARDUINO_VIDS}
        for p in list_ports.comports()
    ]


@app.websocket("/ws/telemetry")
async def telemetry_ws(ws: WebSocket):
    await ws.accept()
    last_sent = None
    try:
        while True:
            latest = station().latest
            if latest is not None and latest is not last_sent:
                await ws.send_json(asdict(latest))
                last_sent = latest
            await asyncio.sleep(0.05)  # revisar seguido, para que el panel web parpadee junto con la placa
    except WebSocketDisconnect:
        pass
