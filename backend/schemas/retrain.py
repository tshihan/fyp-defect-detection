from typing import Literal

from pydantic import Field

from backend.schemas.common import Api


class ModelInUse(Api):
    version: str
    file: str
    line: str


class ReadinessItem(Api):
    icon: str
    title: str
    detail: str


class Readiness(Api):
    model: ModelInUse
    title: str
    step: Literal["review", "compare", "retrain"]
    items: list[ReadinessItem]
    left_out: dict[str, list[str]]
    pool_size: int
    corrections_used: int
    new_corrections: int
    can_retrain: bool
    can_compare: bool
    retrain_hint: str
    compare_hint: str
    note: str
    default_epochs: int
    epochs: int


class StartRetrain(Api):
    domain: str
    kind: Literal["retrain", "control"]
    epochs: int = Field(default=30, ge=1, le=300)


class RetrainJob(Api):
    state: Literal["none", "running", "finished", "dismissed"]
    domain: str | None = None
    product: str | None = None
    kind: str | None = None
    kind_label: str | None = None
    epochs: int | None = None
    started: str | None = None
    elapsed: str | None = None
    epoch: int | None = None
    epochs_total: int | None = None
    tone: str | None = None
    line: str | None = None
    failed: bool | None = None
    log: str | None = None


class HistoryCheck(Api):
    passed: bool
    title: str
    detail: str


class HistoryRun(Api):
    run: str
    kind: Literal["control", "promoted", "rejected"]
    when: str
    title: str
    summary: str
    control_note: str | None = None
    meta: str
    min_class_boxes: int
    checks: list[HistoryCheck]
