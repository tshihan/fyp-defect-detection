from pydantic import Field

from backend.schemas.common import Api, Box


# ── AI quality ──────────────────────────────────────────────────────────────────
class Answer(Api):
    question: str
    color: str
    answer: str
    why: str
    raw: str


class LineCard(Api):
    label: str
    help: str
    before: int
    after: int
    unit: str
    verdict: str
    tone: str
    raw: str


class ClassRow(Api):
    name: str
    rating: str
    ap50: float
    change: str
    tone: str
    raw: str
    note: str
    note_raw: str


class VersionRow(Api):
    version: int
    file: str
    current: bool
    when: str
    summary: str
    facts: list[str]


class Quality(Api):
    domain: str
    file: str
    version: int
    since: str
    retrained: bool
    later_not_promoted: str | None = None
    answers: list[Answer]
    line: list[LineCard]
    classes: list[ClassRow]
    versions: list[VersionRow]
    intro: str | None = None
    legend: str
    class_footer: str | None = None
    compared_with: str | None = None
    no_scores_hint: str | None = None
    max_class_drop: float
    same_threshold: float


# ── Inspection history ──────────────────────────────────────────────────────────
class HistoryListItem(Api):
    run: str
    run_time: str | None = None
    images: int
    input_folder: str | None = None
    flagged: int
    reviewed: int
    state: str
    tone: str


class BarPart(Api):
    status: str
    label: str
    count: int


class LabelValue(Api):
    label: str
    value: str


class ClassCount(Api):
    name: str
    count: int


class Technical(Api):
    fields: list[LabelValue]
    tiles: list[LabelValue]
    classes: list[ClassCount]
    rule: str


class HistoryBox(Api):
    box: int
    class_: str = Field(alias="class")
    confidence: float
    xyxy: list[float]


class HistoryImage(Api):
    image: str
    status: str
    status_label: str
    title: str
    spot_check: bool
    reason: str
    processing_time_s: float | None = None
    image_url: str | None = None
    annotated_url: str | None = None
    image_width: int | None = None
    image_height: int | None = None
    boxes: list[HistoryBox]


class HistoryDetail(Api):
    run: str
    run_time: str | None = None
    images: int
    summary: str
    early: bool
    accept_min: float
    waiting: int
    bar: list[BarPart]
    technical: Technical
    rows: list[HistoryImage]


# ── Human review record ─────────────────────────────────────────────────────────
class BatchListItem(Api):
    export: str
    time: str | None = None
    images: int
    reviewers: list[str]


class ReasonTile(Api):
    key: str
    title: str
    text: str
    corrected: int
    total: int


class Reviewer(Api):
    name: str
    images: int
    corrected: int
    agreed: int
    simulated: bool


class GroupImage(Api):
    image: str
    short: str


class Group(Api):
    verdict: str
    title: str
    text: str
    images: list[GroupImage]


class BatchDetail(Api):
    export: str
    time: str | None = None
    images: int
    summary: str
    notice: str | None = None
    agreed: int
    corrected: int
    reasons: list[ReasonTile]
    reviewers: list[Reviewer]
    groups: list[Group]
    match_iou: float


class StatusBox(Box):
    status: str


class ImageDetail(Api):
    image: str
    short: str
    head: str
    reviewer: str
    reviewed_at: str
    image_url: str | None = None
    image_width: int | None = None
    image_height: int | None = None
    predicted: list[StatusBox]
    final: list[StatusBox]
    fields: list[LabelValue]


# ── Reports ─────────────────────────────────────────────────────────────────────
class ReportFile(Api):
    name: str
    size_kb: int
    url: str | None = None
    modified: float
