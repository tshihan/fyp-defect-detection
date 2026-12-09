from pydantic import Field

from backend.schemas.common import Api, Detection


class RunSummary(Api):
    run: str
    run_time: str | None = None
    model: str | None = None
    input_folder: str | None = None
    images: int
    defect_images: int
    boxes: int
    conf_threshold: float | None = None
    has_review_queue: bool


class RunImage(Api):
    filename: str
    image_url: str | None = None
    annotated_url: str | None = None
    image_width: int | None = None
    image_height: int | None = None
    processing_time_s: float | None = None
    detections: list[Detection]


class RunDetail(RunSummary):
    domain: str | None = None
    product: str | None = None
    pass_images: int
    seconds_per_image: float
    report_url: str | None = None
    results: list[RunImage]


class InspectionRequest(Api):
    domain: str
    folder: str
    conf: float = Field(ge=0.01, le=1.0)
    report: bool = False


class SingleRequest(Api):
    domain: str
    folder: str
    filename: str
    conf: float = Field(ge=0.01, le=1.0)


class SingleResult(Api):
    filename: str
    image_url: str | None = None
    image_width: int
    image_height: int
    detections: list[Detection]


class UploadResult(Api):
    folder: str
    images: int
