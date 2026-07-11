from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.obligations import router as obligations_router
from app.database import Base, engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(
    title="Smart Subscription Registry",
    description="AI-powered platform for managing personal subscriptions and recurring payments",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(obligations_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
