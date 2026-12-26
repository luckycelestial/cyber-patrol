import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.core.db import init_db
from backend.api.routes import upload, clusters, verify, notices, config


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Cyber-Patrol API", version="0.1.0", lifespan=lifespan)

origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload.router, prefix="/api/upload", tags=["upload"])
app.include_router(clusters.router, prefix="/api/clusters", tags=["clusters"])
app.include_router(verify.router, prefix="/api/verify", tags=["verify"])
app.include_router(notices.router, prefix="/api/notices", tags=["notices"])
app.include_router(config.router, prefix="/api/config", tags=["config"])


@app.get("/health")
def health():
    return {"status": "ok"}
