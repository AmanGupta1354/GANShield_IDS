import asyncio
import hmac
import json
import logging
import time
import traceback
from datetime import datetime, timezone
from typing import List, Optional
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException, status, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.orm import Session

from config import settings, DEFAULT_SECRET_KEY, check_secret_key
from database import (
    init_db, get_db, SessionLocal, FlowLog, RequestLog, User, trim_request_logs,
)
from models import (
    UserCreate, Token, PredictionResult, LivePredictionPayload,
    BatchPredictionRequest, DashboardStats, FlowFeatures, GeoBatchRequest,
    MAX_BATCH_FLOWS, MonitoredPortsRequest,
)
from geo import lookup_ip, lookup_ips
from auth import (
    hash_password, authenticate_user, create_access_token,
    get_current_admin, get_current_user, get_user_by_email, login_limiter,
    user_from_token,
)
from predictor import predictor
from pipeline import pipeline
from packet_capture import packet_capture
from pcap_watcher import pcap_watcher_service

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ── WebSocket Connection Manager ───────────────────────────────────────────────

class ConnectionManager:
    """Fans broadcasts out to authenticated WebSocket clients.

    Each client gets a bounded queue drained by its own sender task, so one
    slow client can't stall the broadcast for everyone. When a client's
    queue is full the oldest message is dropped (live counters catch up from
    the dashboard's periodic REST poll)."""

    QUEUE_SIZE = 200

    def __init__(self):
        self.active: dict = {}  # WebSocket -> (queue, sender task)

    def register(self, ws: WebSocket):
        queue: asyncio.Queue = asyncio.Queue(maxsize=self.QUEUE_SIZE)
        task = asyncio.create_task(self._sender(ws, queue))
        self.active[ws] = (queue, task)

    def disconnect(self, ws: WebSocket):
        entry = self.active.pop(ws, None)
        if entry:
            entry[1].cancel()

    async def broadcast(self, data: dict):
        for ws in list(self.active):
            self.send_to(ws, data)

    def send_to(self, ws: WebSocket, data: dict):
        """Queue a message for one client; only its sender task writes."""
        entry = self.active.get(ws)
        if entry is None:
            return
        queue = entry[0]
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(data)

    async def _sender(self, ws: WebSocket, queue: asyncio.Queue):
        try:
            while True:
                await ws.send_json(await queue.get())
        except asyncio.CancelledError:
            raise
        except Exception:
            self.active.pop(ws, None)


manager = ConnectionManager()


# ── Lifespan ───────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    check_secret_key(settings)
    init_db()
    logger.info("✅ Database initialized")
    # The predictor loads at import time, before logging is configured, so
    # its own messages are lost; report what loaded here instead.
    if predictor.is_ready:
        logger.info(f"✅ ML model loaded — {len(predictor.encoder.classes_)} classes")
        if predictor.specialist is not None:
            logger.info(f"✅ Specialist model loaded for {settings.SPECIALIST_CLASSES}")
        elif settings.SPECIALIST_CLASSES:
            logger.warning(
                f"⚠️  Specialist model not loaded — {settings.SPECIALIST_CLASSES} won't be detected"
            )
    else:
        logger.warning("⚠️  ML model not loaded — prediction endpoints will return 503")

    # Bind the pipeline to this running event loop so pcap_watcher (running
    # on background threads) can broadcast predictions over WebSocket
    # without an HTTP round-trip back into this same process.
    pipeline.bind(asyncio.get_running_loop(), manager.broadcast)
    logger.info(
        f"✅ Capture scoped to app traffic — filter: '{settings.CAPTURE_BPF_FILTER}'"
    )
    if len(settings.SECRET_KEY.encode()) < 32:
        logger.warning("⚠️  SECRET_KEY is shorter than 32 bytes; use a longer random key for HS256.")
    if settings.SECRET_KEY == DEFAULT_SECRET_KEY:
        logger.warning(
            "⚠️  Using the built-in development SECRET_KEY (allowed because "
            "DEBUG=true). Set SECRET_KEY in Backend/.env and DEBUG=false "
            "before exposing this server beyond localhost."
        )
    yield
    packet_capture.stop()
    pcap_watcher_service.stop()
    pipeline.bind(None, None)
    logger.info("Server shutdown complete.")


# ── App ────────────────────────────────────────────────────────────────────────

app = FastAPI(title="GANShield IDS API", version="1.0.0", lifespan=lifespan)

# FIXED: CORS must be added BEFORE the global exception handler so headers
# are present on every response including 4xx/5xx
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


# ── Application-layer request logging ──────────────────────────────────────────
# Literal "traffic entering our website" visibility at the HTTP layer,
# independent of the network-flow ML classifier. Cheap, in-memory-batched,
# and skips noisy/self-referential paths (websocket, health polling) so it
# doesn't become its own bottleneck under load.
_REQUEST_LOG_SKIP_PATHS = {"/health", "/ws/live"}


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    if request.url.path not in _REQUEST_LOG_SKIP_PATHS:
        duration_ms = (time.perf_counter() - start) * 1000
        client_ip = request.client.host if request.client else None
        record = {
            "timestamp": datetime.now(timezone.utc),
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round(duration_ms, 2),
            "client_ip": client_ip,
            "user_agent": request.headers.get("user-agent"),
            "content_length": int(response.headers.get("content-length") or 0) or None,
        }
        await _persist_request_log(record)
    return response


# Trimming runs every N inserts rather than on each request, so the cap is
# soft by at most N rows but the hot path stays a single INSERT.
_REQUEST_LOG_TRIM_EVERY = 100
_request_log_inserts = 0


async def _persist_request_log(record: dict):
    """A single SQLite insert + WS broadcast — cheap enough to await inline.
    Deliberately not fire-and-forget: an unawaited task queue would grow
    unbounded under sustained load, trading a latency micro-optimization
    for a memory-growth bug."""
    global _request_log_inserts
    try:
        db = SessionLocal()
        try:
            db.add(RequestLog(**record))
            db.commit()
            _request_log_inserts += 1
            if _request_log_inserts % _REQUEST_LOG_TRIM_EVERY == 0:
                trim_request_logs(db, settings.REQUEST_LOG_MAX_ROWS)
        finally:
            db.close()
        await manager.broadcast({"type": "request", "data": {
            **{k: v for k, v in record.items() if k != "timestamp"},
            "timestamp": record["timestamp"].isoformat(),
        }})
    except Exception:
        logger.exception("Failed to persist request log")


# FIXED: Global exception handler — unhandled 500s now return JSON with CORS
# headers instead of crashing through Starlette's error middleware
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    # Full details go to the server log only; echoing str(exc) to the client
    # would leak paths, SQL or library internals.
    logger.error(f"Unhandled exception on {request.method} {request.url.path}:\n{traceback.format_exc()}")
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=getattr(exc, "headers", None),
    )


# ── Auth Routes ────────────────────────────────────────────────────────────────

def _check_registration_allowed(db: Session, invite_code: Optional[str]) -> bool:
    """Return True if this sign-up is the first account (which becomes the
    admin). Otherwise raise 403 unless open registration is on or the invite
    code matches."""
    if db.query(User.id).first() is None:
        return True
    if settings.ALLOW_OPEN_REGISTRATION:
        return False
    if not settings.INVITE_CODE:
        raise HTTPException(status_code=403, detail="Sign-up is closed on this server. Ask an admin for an account.")
    if not invite_code or not hmac.compare_digest(invite_code.encode(), settings.INVITE_CODE.encode()):
        raise HTTPException(status_code=403, detail="That invite code isn't valid.")
    return False


@app.post("/auth/register", response_model=Token)
def register(user_data: UserCreate, db: Session = Depends(get_db)):
    is_first = _check_registration_allowed(db, user_data.invite_code)
    if get_user_by_email(db, user_data.email):
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        name=user_data.name,
        email=user_data.email,
        hashed_password=hash_password(user_data.password),
        is_admin=is_first,
    )
    db.add(user)
    db.commit()
    token = create_access_token({"sub": user.email})
    return {"access_token": token, "token_type": "bearer"}


@app.post("/auth/login", response_model=Token)
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    client_key = request.client.host if request.client else "unknown"
    retry_after = login_limiter.retry_after(client_key)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-in attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        login_limiter.record_failure(client_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    login_limiter.reset(client_key)
    token = create_access_token({"sub": user.email})
    return {"access_token": token, "token_type": "bearer"}


@app.get("/auth/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "email": current_user.email,
        "name": current_user.name,
        "is_admin": bool(current_user.is_admin),
    }


# ── Prediction Routes ──────────────────────────────────────────────────────────

def _payload_to_dict(p: LivePredictionPayload) -> dict:
    return {
        "features": p.features.model_dump(),
        "src_ip": p.src_ip,
        "dst_ip": p.dst_ip,
        "src_port": p.src_port,
        "dst_port_info": p.dst_port_info,
        "protocol": p.protocol,
    }


# Live capture ingests in-process via pipeline.ingest_rows(); these HTTP
# routes are only for manual/external ingestion, so they require a login —
# otherwise anyone who can reach the API could poison the flow log.
@app.post("/predict/live")
async def predict_live(
    payload: LivePredictionPayload,
    current_user: User = Depends(get_current_admin),
):
    if not predictor.is_ready:
        raise HTTPException(status_code=503, detail="ML model not loaded")
    result = await asyncio.to_thread(
        pipeline.ingest_payloads, [_payload_to_dict(payload)], "http"
    )
    if result["processed"] == 0:
        raise HTTPException(status_code=503, detail="Prediction failed")
    return result


@app.post("/predict/live/batch")
async def predict_live_batch(
    payloads: List[LivePredictionPayload] = Body(max_length=MAX_BATCH_FLOWS),
    current_user: User = Depends(get_current_admin),
):
    if not predictor.is_ready:
        raise HTTPException(status_code=503, detail="ML model not loaded")
    if not payloads:
        return {"status": "empty", "processed": 0}
    # Run off the event loop: predictor.predict_batch + DB writes are
    # blocking (CPU/IO) and would otherwise stall every other request.
    result = await asyncio.to_thread(
        pipeline.ingest_payloads, [_payload_to_dict(p) for p in payloads], "http"
    )
    return result


@app.post("/predict/batch")
def predict_batch(
    request: BatchPredictionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not predictor.is_ready:
        raise HTTPException(status_code=503, detail="ML model not loaded")
    results = predictor.predict_batch([f.model_dump() for f in request.flows])
    return {"results": results, "total": len(results)}


@app.post("/predict/single")
def predict_single(
    features: FlowFeatures,
    current_user: User = Depends(get_current_user),
):
    if not predictor.is_ready:
        raise HTTPException(status_code=503, detail="ML model not loaded")
    label, confidence, is_attack = predictor.predict(features.model_dump())
    return {
        "label": label,
        "confidence": confidence,
        "is_attack": is_attack,
        "suspicious": predictor.is_suspicious(confidence, is_attack),
    }


# ── Dashboard Stats ────────────────────────────────────────────────────────────

@app.get("/stats", response_model=DashboardStats)
def get_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Aggregate in SQL instead of loading the whole flow_logs table into
    # Python on every dashboard poll — this used to be O(n) memory/CPU per
    # request and got worse every time a new flow was logged.
    total = db.query(func.count(FlowLog.id)).scalar() or 0
    total_attacks = (
        db.query(func.count(FlowLog.id)).filter(FlowLog.is_attack == True).scalar() or 0  # noqa: E712
    )
    total_benign = total - total_attacks

    top_rows = (
        db.query(FlowLog.label, func.count(FlowLog.id).label("cnt"))
        .filter(FlowLog.is_attack == True)  # noqa: E712
        .group_by(FlowLog.label)
        .order_by(func.count(FlowLog.id).desc())
        .limit(5)
        .all()
    )
    top_attacks = [{"label": label, "count": cnt} for label, cnt in top_rows]

    recent = (
        db.query(FlowLog)
        .filter(FlowLog.is_attack == True)  # noqa: E712
        .order_by(FlowLog.timestamp.desc())
        .limit(20)
        .all()
    )
    recent_alerts = [
        {
            "id": log.id,
            "label": log.label,
            "confidence": log.confidence,
            "suspicious": log.is_suspicious,
            "timestamp": log.timestamp.isoformat(),
            "src_ip": log.src_ip,
            "dst_ip": log.dst_ip,
        }
        for log in recent
    ]

    return DashboardStats(
        total_flows=total,
        total_attacks=total_attacks,
        total_benign=total_benign,
        attack_rate=(total_attacks / total) if total > 0 else 0.0,
        top_attacks=top_attacks,
        recent_alerts=recent_alerts,
    )


# ── Application-layer traffic logs ─────────────────────────────────────────────

@app.get("/requests/logs")
def get_request_logs(
    limit: int = 100,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    limit = max(1, min(limit, 1000))
    logs = (
        db.query(RequestLog)
        .order_by(RequestLog.timestamp.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "timestamp": r.timestamp.isoformat(),
            "method": r.method,
            "path": r.path,
            "status_code": r.status_code,
            "duration_ms": r.duration_ms,
            "client_ip": r.client_ip,
            "user_agent": r.user_agent,
            "content_length": r.content_length,
        }
        for r in logs
    ]


MAX_LOGS_PAGE = 5000


@app.get("/logs")
def get_logs(
    limit: int = 100,
    attack_only: bool = False,
    after_id: int = 0,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Newest flows first. after_id returns only rows newer than that id, so
    the dashboard can poll incrementally instead of re-reading everything."""
    limit = max(1, min(limit, MAX_LOGS_PAGE))
    q = db.query(FlowLog)
    if attack_only:
        q = q.filter(FlowLog.is_attack == True)  # noqa: E712
    if after_id > 0:
        q = q.filter(FlowLog.id > after_id)
    logs = q.order_by(FlowLog.id.desc()).limit(limit).all()
    return [
        {
            "id": l.id,
            "label": l.label,
            "confidence": l.confidence,
            "is_attack": l.is_attack,
            "suspicious": l.is_suspicious,
            "timestamp": l.timestamp.isoformat(),
            "src_ip": l.src_ip,
            "dst_ip": l.dst_ip,
            "src_port": l.src_port,
            "dst_port": l.dst_port,
        }
        for l in logs
    ]

@app.delete("/logs/benign")
def delete_benign_logs(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    deleted_count = db.query(FlowLog).filter(FlowLog.is_attack == False).delete()
    db.commit()
    return {"status": "success", "deleted": deleted_count}


# ── Geolocation ────────────────────────────────────────────────────────────────

@app.get("/geo/ip/{ip}")
def geo_lookup_ip(ip: str, current_user: User = Depends(get_current_user)):
    return lookup_ip(ip)


@app.post("/geo/batch")
def geo_lookup_batch(
    body: GeoBatchRequest,
    current_user: User = Depends(get_current_user),
):
    return lookup_ips(body.ips)


# ── Capture Control ────────────────────────────────────────────────────────────

@app.post("/capture/start")
def start_capture(
    interface: Optional[str] = None,
    current_user: User = Depends(get_current_admin),
):
    packet_capture.interface = interface or settings.CAPTURE_INTERFACE
    packet_capture.bpf_filter = settings.CAPTURE_BPF_FILTER
    try:
        packet_capture.start()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    pcap_watcher_service.start()
    return {
        "status": "started",
        "interface": packet_capture.interface,
        "bpf_filter": packet_capture.bpf_filter,
        "monitored_ports": settings.MONITORED_PORTS,
    }


@app.post("/capture/stop")
def stop_capture(current_user: User = Depends(get_current_admin)):
    packet_capture.stop()
    pcap_watcher_service.stop()
    return {"status": "stopped"}


@app.put("/capture/ports")
def set_monitored_ports(
    body: MonitoredPortsRequest,
    current_user: User = Depends(get_current_admin),
):
    """Change which TCP ports are captured, without restarting the server.
    Only while capture is stopped; the new filter applies on the next start.
    Not persisted: set MONITORED_PORTS in Backend/.env to keep it."""
    if packet_capture.is_running():
        raise HTTPException(status_code=409, detail="Stop capture before changing monitored ports")
    settings.MONITORED_PORTS = sorted(set(body.ports))
    packet_capture.bpf_filter = settings.CAPTURE_BPF_FILTER
    return {"monitored_ports": settings.MONITORED_PORTS, "bpf_filter": packet_capture.bpf_filter}


@app.get("/capture/status")
def capture_status(current_user: User = Depends(get_current_user)):
    return {
        "packet_capture": packet_capture.is_running(),
        "pcap_watcher": pcap_watcher_service.is_running(),
        "interface": packet_capture.interface,
        "available_interfaces": packet_capture.get_interfaces(),
        "bpf_filter": packet_capture.bpf_filter,
        "monitored_ports": settings.MONITORED_PORTS,
        "last_error": packet_capture.last_error,
    }


# ── WebSocket ──────────────────────────────────────────────────────────────────

WS_AUTH_TIMEOUT_S = 5
WS_POLICY_VIOLATION = 1008


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    """Clients must send {"type": "auth", "token": "<JWT>"} as their first
    message (browsers can't set headers on a WebSocket, and a token in the
    URL would end up in access logs). Only then do they receive broadcasts."""
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_text(), WS_AUTH_TIMEOUT_S)
        msg = json.loads(first)
        token = msg.get("token") if isinstance(msg, dict) and msg.get("type") == "auth" else None
    except (asyncio.TimeoutError, ValueError, WebSocketDisconnect):
        token = None
    db = SessionLocal()
    try:
        user = await asyncio.to_thread(user_from_token, db, token)
    finally:
        db.close()
    if user is None:
        await websocket.close(code=WS_POLICY_VIOLATION, reason="Authentication required")
        return

    manager.register(websocket)
    logger.info(f"WebSocket connected: {websocket.client} ({user.email})")
    try:
        manager.send_to(websocket, {"type": "auth_ok"})
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                manager.send_to(websocket, {"type": "pong"})
    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        manager.disconnect(websocket)


# ── Health ─────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {
        "status": "ok",
        "model_loaded": predictor.is_ready,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=settings.HOST, port=settings.PORT, reload=settings.DEBUG)
