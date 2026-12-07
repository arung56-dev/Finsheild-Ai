from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import accounts, alerts, ato, auth, dashboard, demo, import_routes, investigations, mule, upi
from app.config import get_settings
from app.database import SessionLocal, check_database_connection, ensure_tables_initialized
from app.models.entities import Account
from app.services.synthetic_data import seed_baseline_dataset, seed_default_users

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_tables_initialized()
    db = SessionLocal()
    try:
        if settings.demo_features_enabled:
            seed_default_users(db)
            if db.query(Account).count() == 0:
                seed_baseline_dataset(db, run_detection=True)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="FinShield AI — Cross-Channel Financial Fraud Intelligence & Investigation Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(upi.router)
app.include_router(mule.router)
app.include_router(ato.router)
app.include_router(investigations.router)
app.include_router(alerts.router)
app.include_router(accounts.router)
app.include_router(demo.router)
app.include_router(import_routes.router)


@app.get("/api/health")
def health_check():
    db_ok, db_info = check_database_connection()
    return {
        "status": "healthy" if db_ok else "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "database": "connected" if db_ok else "disconnected",
        "dialect": db_info if db_ok else "unknown",
        "mode": (
            "simulated_telemetry" if settings.environment.lower() == "development" else settings.environment
        ),
    }
