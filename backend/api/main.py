import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from backend.core.db import init_db
from backend.core.monitor import start_scheduler, stop_scheduler
from backend.api.routes import upload, clusters, verify, notices, config, monitor


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(title="Cyber-Patrol API", version="0.1.0", lifespan=lifespan)

raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000")
origins = [o.strip() for o in raw_origins.split(",") if o.strip() and o.strip() != "*"]
if not origins:
    origins = ["http://localhost:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(upload.router, prefix="/api/upload", tags=["upload"])
app.include_router(clusters.router, prefix="/api/clusters", tags=["clusters"])
app.include_router(verify.router, prefix="/api/verify", tags=["verify"])
app.include_router(notices.router, prefix="/api/notices", tags=["notices"])
app.include_router(config.router, prefix="/api/config", tags=["config"])
app.include_router(monitor.router, prefix="/api/monitor", tags=["monitor"])


@app.get("/health")
def health():
    return {"status": "ok"}
