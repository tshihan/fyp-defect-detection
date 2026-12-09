"""FastAPI app: JSON API under /api, read-only image/PDF folders under /files, and (when it has been
built) the React frontend, with a fallback to index.html so client-side routes survive a refresh."""
import sys

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import settings
from backend.routers import audit, config, inspect, jobs, retrain, review
from backend.schemas.common import Health


def create_app() -> FastAPI:
    app = FastAPI(title="Defect Detection Pipeline API", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api = APIRouter(prefix="/api")

    @api.get("/health", tags=["system"], response_model=Health)
    def health():
        # sys.executable matters: retrain jobs are started with it, so it must be the main .venv
        return {"status": "ok", "python": sys.executable}

    for module in (config, inspect, review, retrain, audit, jobs):
        api.include_router(module.router)
    app.include_router(api)

    @app.exception_handler(KeyError)
    async def unknown_key(_: Request, exc: KeyError):  # an unknown product domain
        return JSONResponse({"detail": f"Not found: {exc.args[0]}"}, status_code=404)

    @app.exception_handler(FileNotFoundError)
    async def missing(_: Request, exc: FileNotFoundError):
        return JSONResponse({"detail": f"Not found: {exc}"}, status_code=404)

    @app.exception_handler(ValueError)
    async def bad_value(_: Request, exc: ValueError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    # Read-only folders (StaticFiles refuses paths that climb out of the folder)
    for prefix, folder in settings.FILE_ROOTS.items():
        folder.mkdir(parents=True, exist_ok=True)
        app.mount(f"/files/{prefix}", StaticFiles(directory=folder), name=f"files-{prefix}")

    dist = settings.FRONTEND_DIST
    if (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith(("api/", "files/")):
                raise HTTPException(404)
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return app


app = create_app()
