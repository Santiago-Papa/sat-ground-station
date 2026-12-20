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

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ground.frame import Ack
from ground.live import open_link
from ground.station import GroundStation


PANEL = Path(__file__).parent / "static" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # al arrancar el servidor: abrir el enlace y empezar a recibir
    app.state.source = os.environ.get("GROUND_PORT", "sim")
    app.state.station = GroundStation(open_link(app.state.source))
    app.state.station.start()
    yield
    # al apagar el servidor: cerrar el enlace
    app.state.station.stop()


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
        link = open_link(req.source)  # primero abrir la nueva: si falla, la vieja sigue andando
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"cannot open {req.source}: {exc}")
    station().stop()
    app.state.station = GroundStation(link)
    app.state.station.start()
    app.state.source = req.source
    return {"source": req.source}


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
            await asyncio.sleep(0.2)
    except WebSocketDisconnect:
        pass
