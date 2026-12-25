from collections import defaultdict, deque
from contextlib import asynccontextmanager
import logging
import time
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.routes import (
    analytics,
    audit_logs,
    auth,
    chatbot,
    claims,
    customers,
    decisions,
    delivery,
    events,
    evidence,
    graph,
    investigations,
    notifications,
    orders,
    policies,
    products,
    reports,
    simulation,
    supervisor,
    system,
    users,
)
from app.core.config import get_effective_jwt_secret, get_settings, resolve_runtime_config
from app.core.workflow import migrate_legacy_workflow_data
from app.database.mongodb import ensure_indexes, mongo_manager
from app.services.seed_service import ensure_delivery_agents, ensure_initial_admin, seed_database


logger = logging.getLogger("return_shield_ai.startup")
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)
_MAX_RATE_IPS = 2048


def _prune_rate_buckets(now: float, window_sec: float = 60.0) -> None:
    """Remove expired timestamps and evict empty IP entries to bound memory."""
    stale_keys: list[str] = []
    for ip, q in _rate_buckets.items():
        while q and (now - q[0]) >= window_sec:
            q.popleft()
        if not q:
            stale_keys.append(ip)
    for ip in stale_keys:
        _rate_buckets.pop(ip, None)
    if len(_rate_buckets) > _MAX_RATE_IPS:
        for ip in list(_rate_buckets.keys())[: len(_rate_buckets) - _MAX_RATE_IPS]:
            _rate_buckets.pop(ip, None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = mongo_manager.connect()
    try:
        ensure_indexes(db)
        if db["users"].count_documents({}) == 0:
            seed_database(db, force_reset=False)
        ensure_initial_admin(db)
        ensure_delivery_agents(db)
        migrate_legacy_workflow_data(db)
        if get_settings().APP_ENV != "test":
            from app.chatbot.ingestion import sync_default_knowledge_base
            if db["chatbot_knowledge_documents"].count_documents({}) == 0:
                sync_default_knowledge_base(db)
    except Exception as exc:
        # Allow app startup so /system/health exposes sanitized status; never log raw URI/credentials.
        sanitized = str(exc).split("@")[-1]
        logger.error("MongoDB startup check failed (%s): %s", type(exc).__name__, sanitized)
    yield
    mongo_manager.close()


def create_app() -> FastAPI:
    settings = get_settings()
    get_effective_jwt_secret(settings)
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Agentic E-Commerce Return Fraud Investigation & Risk Intelligence Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def simple_rate_limit(request: Request, call_next):
        if settings.APP_ENV != "test":
            client_ip = request.client.host if request.client else "unknown"
            now = time.time()
            q = _rate_buckets[client_ip]
            while q and (now - q[0]) >= 60.0:
                q.popleft()
            if len(_rate_buckets) > 256:
                _prune_rate_buckets(now, 60.0)
            rpm_limit = settings.RATE_LIMIT_REQUESTS_PER_MINUTE
            if mongo_manager.client is not None:
                try:
                    rpm_limit = resolve_runtime_config(mongo_manager.get_db())["rate_limit_rpm"]
                except Exception:
                    pass
            if len(q) >= rpm_limit:
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Try again shortly."})
            q.append(now)
        return await call_next(request)

    prefix = settings.API_V1_PREFIX
    for router_mod in [
        auth,
        users,
        customers,
        products,
        orders,
        claims,
        delivery,
        events,
        evidence,
        investigations,
        graph,
        analytics,
        policies,
        decisions,
        supervisor,
        reports,
        audit_logs,
        simulation,
        notifications,
        chatbot,
        system,
    ]:
        app.include_router(router_mod.router, prefix=prefix)

    @app.get("/")
    def root():
        return {"service": settings.APP_NAME, "version": settings.APP_VERSION, "docs": "/docs"}

    return app


app = create_app()
