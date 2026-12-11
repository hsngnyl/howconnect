import asyncio
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import os
import time
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text

from app.api import admin, auth, connections, graph_search, i18n, intros, reports, social_sync
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.models.entities import Connection, Profile
from app.repositories.graph_repository import graph_repo
from app.services.analytics import seed_analytics_if_empty
from app.services.auto_browser_sync import auto_sync_manager
from app.services.auto_discovery import discovery_engine
from app.services.seed import ensure_admin_account, seed_demo_data


def _ensure_db_indexes_and_columns() -> None:
    """Mevcut SQLite/PostgreSQL veritabanında gerekli sütun ve indeksleri güvenle tamamlar."""
    is_sqlite = settings.DATABASE_URL.startswith("sqlite")
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    if "profiles" in tables:
        if is_sqlite:
            cols = {c["name"] for c in insp.get_columns("profiles")}
            with engine.begin() as conn:
                if "is_admin" not in cols:
                    conn.execute(text("ALTER TABLE profiles ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT 0"))
                if "username" not in cols:
                    conn.execute(text("ALTER TABLE profiles ADD COLUMN username VARCHAR(100)"))
                    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_profiles_username ON profiles (username)"))
                if "languages" not in cols:
                    conn.execute(text("ALTER TABLE profiles ADD COLUMN languages JSON NOT NULL DEFAULT '[]'"))
                if "avatar_url" not in cols:
                    conn.execute(text("ALTER TABLE profiles ADD COLUMN avatar_url VARCHAR(500)"))
        with engine.begin() as conn:
            # Milyon ölçekli sorgu performansı için bileşik ve ikincil indeksler
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_profiles_type_hidden_created ON profiles (profile_type, is_hidden, created_at)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_profiles_created_by ON profiles (created_by_id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_profiles_notable ON profiles (is_notable, is_hidden)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_profiles_city_country ON profiles (city, country)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_profiles_created_at ON profiles (created_at DESC)"))
    if "connections" in tables:
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_connections_src_tgt ON connections (source_id, target_id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_connections_tgt_src ON connections (target_id, source_id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_connections_created_at ON connections (created_at DESC)"))


_GRAPH_READY = False


def _rebuild_graph_in_thread() -> None:
    global _GRAPH_READY
    db = SessionLocal()
    try:
        graph_repo.rebuild_from_session(db)
        _GRAPH_READY = True
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _GRAPH_READY
    Base.metadata.create_all(bind=engine)
    _ensure_db_indexes_and_columns()
    db = SessionLocal()
    try:
        seed_demo_data(db)
        ensure_admin_account(db)
        seed_analytics_if_empty(db)
        # Sunucu kapanışında yarım kalmış (RUNNING) senkronizasyon işlerini temizle
        from datetime import datetime, timezone
        from app.models.entities import SyncJob

        for sj in db.query(SyncJob).filter(SyncJob.status == "RUNNING").all():
            sj.status = "COMPLETED" if (sj.total_fetched or 0) > 0 else "FAILED"
            sj.finished_at = datetime.now(timezone.utc)
            sj.error_message = "Sunucu yeniden başlatıldığı için oturum sonlandırıldı."
        db.commit()
        if os.getenv("PYTEST_CURRENT_TEST"):
            graph_repo.rebuild_from_session(db)
            _GRAPH_READY = True
    finally:
        db.close()

    graph_task: asyncio.Task | None = None
    if not os.getenv("PYTEST_CURRENT_TEST"):
        _GRAPH_READY = False
        graph_task = asyncio.create_task(asyncio.to_thread(_rebuild_graph_in_thread))

    auto_sync_manager.start_periodic_scheduler()
    discovery_engine.start_loop()
    yield
    if graph_task and not graph_task.done():
        graph_task.cancel()
    await discovery_engine.stop_loop()
    await auto_sync_manager.shutdown()


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=1)

_AUTH_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_AUTH_RATE_LIMIT = 40  # 60 saniyede IP başına maks giriş/kayıt isteği
_AUTH_RATE_WINDOW = 60.0


def _resolve_client_ip(request: Request) -> str:
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip and cf_ip.strip():
        return cf_ip.strip()
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first_ip = xff.split(",")[0].strip()
        if first_ip:
            return first_ip
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    path = request.url.path
    if request.method == "POST" and path in (
        f"{settings.API_V1_PREFIX}/auth/login",
        f"{settings.API_V1_PREFIX}/auth/register",
    ):
        client_ip = _resolve_client_ip(request)
        if client_ip not in ("testclient",):
            now = time.monotonic()
            bucket = _AUTH_RATE_BUCKETS[client_ip]
            while bucket and now - bucket[0] > _AUTH_RATE_WINDOW:
                bucket.popleft()
            if len(bucket) >= _AUTH_RATE_LIMIT:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Çok fazla deneme yapıldı. Lütfen 1 dakika sonra tekrar deneyin."},
                )
            bucket.append(now)

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


# CORSMiddleware en dışta çalışsın ki 429/500 gibi erken yanıtlar da CORS başlıklarını taşısın
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|https://.*\.trycloudflare\.com|https://.*\.vercel\.app|https://.*\.pages\.dev|https://.*\.onrender\.com|chrome-extension://.*)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(connections.router, prefix=settings.API_V1_PREFIX)
app.include_router(social_sync.router, prefix=settings.API_V1_PREFIX)
app.include_router(graph_search.router, prefix=settings.API_V1_PREFIX)
app.include_router(intros.router, prefix=settings.API_V1_PREFIX)
app.include_router(admin.router, prefix=settings.API_V1_PREFIX)
app.include_router(reports.router, prefix=settings.API_V1_PREFIX)
app.include_router(i18n.router, prefix=settings.API_V1_PREFIX)


@app.get("/health")
def health_check():
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "service": settings.APP_NAME,
        "database": "connected" if db_ok else "error",
        "graph_ready": _GRAPH_READY,
        "graph_nodes": graph_repo.graph.number_of_nodes(),
        "graph_edges": graph_repo.graph.number_of_edges(),
        "discovery_enabled": discovery_engine.enabled,
    }
