from pydantic import Field

from backend.schemas.common import Api, Box


class SentStatus(Api):
    sent_at: str
    queued: int
    collected: int
    trained_into: str | None = None


class RunOption(Api):
    run: str
    run_time: str | None = None
    input_folder: str
    images: int
    conf_threshold: float | None = None
    sent: SentStatus | None = None


class ReviewDefaults(Api):
    review_min: float
    accept_min: float
    spot_check: float
    seed: int


class QueueParams(Api):
    review_min: float = Field(ge=0, le=1)
    accept_min: float = Field(ge=0, le=1)
    spot_check: float = Field(ge=0, le=1)
    seed: int = 42
    manual: list[str] = []


class SendRequest(QueueParams):
    excluded: list[str] = []


class QueueItem(Api):
    filename: str
    min_confidence: float | None = None
    reasons: list[str]
    annotated_url: str | None = None


class QueuePreview(Api):
    run: str
    total: int
    warnings: list[str]
    sent: SentStatus | None = None
    flagged: int
    low_confidence: int
    spot_check: int
    manual: int
    auto_accepted: int
    filenames: list[str]
    queue: list[QueueItem]


class ReviewInspection(Api):
    run: str
    queued: int
    remaining: int
    not_collected: int


class ReviewProgress(Api):
    online: bool
    project_found: bool
    project_title: str
    queued: int
    reviewed: int
    skipped: int
    remaining: int
    not_collected: int
    already_collected: int
    project_url: str | None = None
    next_task_url: str | None = None
    inspections: list[ReviewInspection] = Field(default_factory=list)


class CorrectionItem(Api):
    filename: str
    short_name: str
    reasons: str
    unchanged: bool
    predicted_boxes: int
    final_boxes: int
    boxes_kept: int
    boxes_removed_or_changed: int
    boxes_added_or_changed: int
    reviewer: str
    reviewed_at: str
    before_url: str | None = None
    after_url: str | None = None
    after_width: int | None = None
    after_height: int | None = None
    after_boxes: list[Box]


class Corrections(Api):
    export: str
    collected_at: str | None = None
    path: str
    reviewers: list[str]
    reviewed: int
    corrected: int
    accepted: int
    boxes_model: int
    boxes_final: int
    items: list[CorrectionItem]
