from contextlib import asynccontextmanager
import time
from collections import defaultdict
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.routes import (
    analytics,
    audit_logs,
    auth,
    claims,
    customers,
    decisions,
    evidence,
    graph,
    investigations,
    notifications,
    orders,
    policies,
    products,
    reports,
    simulation,
    system,
    users,
)
from app.core.config import get_settings
from app.database.mongodb import ensure_indexes, mongo_manager
from app.services.seed_service import seed_database


_rate_buckets: dict[str, list[float]] = defaultdict(list)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = mongo_manager.connect()
    try:
        ensure_indexes(db)
        if db["users"].count_documents({}) == 0:
            seed_database(db, force_reset=False)
    except Exception:
        # Allow app startup even if DB connection is temporarily unavailable; /system/health reports status
        pass
    yield
    mongo_manager.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Agentic E-Commerce Return Fraud Investigation & Risk Intelligence Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def simple_rate_limit(request: Request, call_next):
        if settings.APP_ENV != "test":
            client_ip = request.client.host if request.client else "unknown"
            now = time.time()
            window = [t for t in _rate_buckets[client_ip] if now - t < 60.0]
            window.append(now)
            _rate_buckets[client_ip] = window
            if len(window) > settings.RATE_LIMIT_REQUESTS_PER_MINUTE:
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Try again shortly."})
        return await call_next(request)

    prefix = settings.API_V1_PREFIX
    for router_mod in [
        auth,
        users,
        customers,
        products,
        orders,
        claims,
        evidence,
        investigations,
        graph,
        analytics,
        policies,
        decisions,
        reports,
        audit_logs,
        simulation,
        notifications,
        system,
    ]:
        app.include_router(router_mod.router, prefix=prefix)

    @app.get("/")
    def root():
        return {"service": settings.APP_NAME, "version": settings.APP_VERSION, "docs": "/docs"}

    return app


app = create_app()
