from fastapi import FastAPI

from app.config import settings

app = FastAPI(
    title="System Strefy Płatnego Parkowania",
    version=settings.app_version,
    description="API do zarządzania prostą strefą płatnego parkowania.",
)


@app.get("/")
async def root():
    return {
        "name": app.title,
        "env": settings.app_env,
        "version": app.version,
    }


@app.get("/health")
async def health():
    return {"status": "ok"}
