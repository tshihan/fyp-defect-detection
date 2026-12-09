from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Api(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class Health(Api):
    status: str
    python: str


class Stage(Api):
    stage: str
    measured: bool
    median_ms: float | None = None
    budget_s: float | None = None


class Speed(Api):
    seconds_per_image: float
    budget_s: float
    verdict: str
    passed: bool
    complete: bool
    images: int
    machine: str
    measured_at: str
    pdf_report_images: int
    pdf_report_s: float
    stages: list[Stage]


class Product(Api):
    domain: str
    label: str
    short: str
    classes: list[str]
    grayscale: bool
    ls_title: str
    model_file: str
    model_version: int
    suggested_conf: float
    speed: Speed | None = None


class LabelStudioStatus(Api):
    online: bool
    url: str


class Config(Api):
    products: list[Product]
    labelstudio: LabelStudioStatus
    retraining_domain: str | None = None


class Folder(Api):
    name: str
    images: int


class FolderImage(Api):
    filename: str
    url: str | None = None


class FolderImages(Api):
    folder: str
    images: list[FolderImage]


class Job(Api):
    id: str
    kind: str
    title: str
    status: Literal["queued", "running", "done", "failed"]
    progress: float | None = None
    message: str = ""
    log: str = ""
    result: Any = None
    error: str | None = None
    created_at: str


class JobRef(Api):
    job_id: str


class Detection(Api):
    class_: str = Field(alias="class")
    confidence: float
    bbox_xyxy: list[float]


class Box(Api):
    class_: str = Field(alias="class")
    xyxy: list[float]
    confidence: float | None = None
