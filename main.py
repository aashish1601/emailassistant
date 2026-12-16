import asyncio
import contextlib
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.dependencies import get_container
from app.routes.emails import FRONTEND_DIST, router as emails_router
from app.routes.rag import router as rag_router

logging.basicConfig(level=logging.INFO)

# Fail fast at startup if configuration or existing FAISS state is invalid
container = get_container()


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Run background Excel sync loop while the FastAPI app is running."""
    stop_event = asyncio.Event()
    watcher_task: asyncio.Task | None = None

    if (
        container.settings.excel_file_path
        and container.settings.excel_sync_interval_seconds > 0
    ):
        watcher_task = asyncio.create_task(container.excel_sync.watch_loop(stop_event))

    try:
        yield
    finally:
        stop_event.set()
        if watcher_task is not None:
            watcher_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher_task


app = FastAPI(title="SmartMail AI", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(emails_router)
app.include_router(rag_router)

assets_dir = FRONTEND_DIST / "assets"
if assets_dir.is_dir():
    app.mount("/ui/assets", StaticFiles(directory=assets_dir), name="ui-assets")
