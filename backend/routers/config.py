from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from backend.schemas.common import Config, Folder, FolderImages, LabelStudioStatus
from backend.schemas.inspect import UploadResult
from backend.services import context, inspect, labelstudio, retrain

router = APIRouter(tags=["config"])


@router.get("/config", response_model=Config)
def get_config():
    """Products with their current model and benchmark, Label Studio status, and which product is being retrained."""
    return {"products": context.products(), "labelstudio": labelstudio.status(),
            "retraining_domain": retrain.active_domain()}


@router.get("/labelstudio/status", response_model=LabelStudioStatus)
def labelstudio_status():
    return labelstudio.status()


@router.get("/products/{domain}/folders", response_model=list[Folder])
def folders(domain: str):
    context.domain_spec(domain)
    return context.input_folders(domain)


@router.get("/folders/images", response_model=FolderImages)
def folder_images(folder: str):
    """Image files of an input folder (the conveyor walks through these)."""
    names = context.folder_images(folder)
    base = context.resolve_input_folder(folder)
    return {"folder": folder, "images": [{"filename": n, "url": context.file_url(base / n)} for n in names]}


@router.post("/uploads", response_model=UploadResult)
async def upload(domain: str = Form(...), files: list[UploadFile] = File(...)):
    """Keep uploaded images in input_images/uploads/ so they can still be sent to review later."""
    context.domain_spec(domain)
    data = [(f.filename or "image", await f.read()) for f in files]
    try:
        folder = await run_in_threadpool(inspect.save_uploads, domain, data)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"folder": folder, "images": len(context.folder_images(folder))}
