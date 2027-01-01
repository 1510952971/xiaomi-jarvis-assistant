from contextlib import asynccontextmanager
from typing import AsyncIterator

import uvicorn
from fastapi import FastAPI

from .config import Settings
from .db import Store
from .llm import OpenAICompatibleClient
from .routers import device, events, memory, tasks
from .scheduler import SchedulerService
from .ws import DeviceHub


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store = Store(cfg.jarvis_db_path)
        store.init_db()
        hub = DeviceHub()
        llm = OpenAICompatibleClient(
            base_url=cfg.openai_base_url,
            api_key=cfg.openai_api_key.get_secret_value(),
            model=cfg.openai_model,
        )
        scheduler = SchedulerService(store, hub, poll_seconds=cfg.scheduler_poll_seconds)

        app.state.settings = cfg
        app.state.store = store
        app.state.hub = hub
        app.state.llm = llm
        app.state.scheduler = scheduler

        scheduler.start()
        try:
            yield
        finally:
            await scheduler.stop()

    app = FastAPI(title="Jarvis Dot Brain", version="0.1.0", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": "0.1.0"}

    app.include_router(events.router)
    app.include_router(tasks.router)
    app.include_router(memory.router)
    app.include_router(device.router)
    return app


app = create_app()

if __name__ == "__main__":
    cfg = Settings()
    uvicorn.run("app.main:app", host=cfg.jarvis_host, port=cfg.jarvis_port, reload=False)
