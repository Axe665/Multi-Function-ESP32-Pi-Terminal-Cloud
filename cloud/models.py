"""云端契约：消费边的 edge-report.v1，产出 ai.report.v1。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

RISK = Literal["info", "watch", "alert"]
RAW_KEYS = {"user_id", "userId", "user_name", "userName", "subject",
            "min", "max",   # 文档 §8.2：出端前去掉 min/max
            "values", "raw", "raw_samples", "samples", "records"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ReportDevice(Strict):
    device_id: str
    scene: str
    modules: list[int] = Field(default_factory=list)
    last_seen: int | None = None
    online: bool = False


class DailyAggregate(Strict):
    device_id: str
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    metric: str
    n_subjects: int
    n_samples: int
    mean: float
    slope: float
    z: float
    k: int
    # 端/边带来的元信息；缺失时云端按 metric 名兜底
    module_id: int = 0
    label: str = ""
    unit: str = ""
    table: str = "samples"


class ReportAdvice(Strict):
    device_id: str
    text: str
    risk: RISK
    confidence: float
    source: str
    created_at: int


class WordFreq(Strict):
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    word: str
    count: int


class ReportPrivacy(Strict):
    k_min: int = 5
    suppressed_buckets: int = 0
    raw_rejected: int = 0
    subjects_total: int = 0
    # 边在关掉个性化时带 false（文档 §8.5）；可选字段，老边不带也能收
    personalization: bool = True
    # 文档 §8.3/§11.1：群体分析必须显式开启。缺字段按关处理，
    # 否则老边（不带这个字段）会被默认当成同意了群体分析。
    group_analysis: bool = False


class Period(Strict):
    from_: int = Field(alias="from")
    to: int


class EdgeReport(Strict):
    schema_: Literal["orpi.edge.report.v1"] = Field(alias="schema")
    report_id: str = Field(min_length=8, max_length=64)
    edge_id: str
    edge_name: str = ""
    # 文档 §6.2 要求记边版本；§7.3.1 允许加可选字段，老边不带就写 unknown
    edge_version: str = ""
    sent_at: int
    period: Period
    devices: list[ReportDevice] = Field(default_factory=list, max_length=64)
    telemetry_daily: list[DailyAggregate] = Field(default_factory=list, max_length=4096)
    advice: list[ReportAdvice] = Field(default_factory=list, max_length=256)
    word_freq: list[WordFreq] = Field(default_factory=list, max_length=512)
    privacy: ReportPrivacy

    @model_validator(mode="after")
    def _no_low_k(self):
        # 门槛跟配置走：以前写死 5，把 CLOUD_K_MIN 调到 10 也只用 5 拦
        from . import config
        low = [r for r in self.telemetry_daily if r.k < config.K_MIN]
        if low:
            raise ValueError(f"k<{config.K_MIN} 的聚合不允许上云（{len(low)} 行）")
        return self


# ---------------------------------------------------------------- AI 报告

class Finding(Strict):
    label: str
    detail: str
    risk: RISK = "info"


class AiReportContent(Strict):
    schema_: Literal["ai.report.v1"] = Field(alias="schema", default="ai.report.v1")
    task: str = "weekly_narrative"
    scope: Literal["fleet", "edge", "device"]
    scope_id: str | None = None
    period: dict[str, str]
    headline: str = Field(min_length=1, max_length=80)
    narrative: str = Field(min_length=1, max_length=1200)
    findings: list[Finding] = Field(default_factory=list, max_length=8)
    actions: list[str] = Field(default_factory=list, max_length=5)
    confidence: Literal["high", "low"] = "high"


class ModelMetric(Strict):
    """orpi.model.request.v1 的单条指标（端仓 contracts/model/request.v1.json）。

    白名单只到 n/mean/slope/z：没有 min/max/subject/原始序列，边和云都按这份
    定义验；多一个字段就是 422。
    """

    metric: str = Field(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$", max_length=128)
    window_ms: int = Field(ge=300000, le=86400000, multiple_of=300000)
    n: int = Field(ge=1)
    mean: float
    slope: float
    z: float


class ModelRequest(Strict):
    """端 → 边 → 云的 L1-out 趋势请求（方案 §4.5 model API）。"""

    schema_: str = Field(default="orpi.model.request.v1", alias="schema")
    request_id: str = Field(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    task: Literal["trend_advice"] = "trend_advice"
    data_class: Literal["L1-out"] = "L1-out"
    metrics: list[ModelMetric] = Field(min_length=1, max_length=64)
    locale: str = Field(pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$", max_length=32)
    max_tokens: int = Field(ge=1, le=1024)
