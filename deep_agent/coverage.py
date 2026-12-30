"""C100217 area coverage configuration and per-run evidence."""

import math
import re
from typing import Literal

from pydantic import Field, model_validator

from .module_registry import ModuleAdapter, register_adapter
from .scenario import Input

_BLOCK = re.compile(r"(?im)^[ \t]*sensor_coverage\b")
_NAME = r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$"


def requests_coverage(files):
    return any(_BLOCK.search(text) for name, text in files.items() if not name.lower().endswith(".md"))


def count_coverage_blocks(files):
    return sum(
        len(_BLOCK.findall(text))
        for name, text in files.items()
        if not name.lower().endswith(".md")
    )


class CoverageRequest(Input):
    platform: str = Field(pattern=_NAME)
    sensor: str = Field(pattern=_NAME)
    zone: str | None = Field(default=None, pattern=_NAME, description="Existing fixed global WSF zone name")
    center_latitude: float | None = Field(default=None, ge=-90, le=90)
    center_longitude: float | None = Field(default=None, ge=-180, le=180)
    length_km: float | None = Field(default=None, gt=0, description="East-west span")
    width_km: float | None = Field(default=None, gt=0, description="North-south span")
    sample_height_m: float = Field(ge=0, description="Height above terrain")
    latitude_interval_deg: float = Field(default=0.005, gt=0, le=180)
    longitude_interval_deg: float = Field(default=0.005, gt=0, le=360)
    start_sec: float = Field(default=0, ge=0, le=86400)
    stop_sec: float | None = Field(default=None, ge=0, le=86400)
    update_interval_sec: float = Field(default=1, gt=0)

    @model_validator(mode="after")
    def check_area(self):
        rectangle = (self.center_latitude, self.center_longitude, self.length_km, self.width_km)
        if self.zone is None and None in rectangle:
            raise ValueError("请指定 zone，或完整填写矩形的中心经纬度和长宽")
        if self.zone is not None and any(value is not None for value in rectangle):
            raise ValueError("zone 和矩形参数不能同时使用")
        return self

    def attach(self, draft):
        if requests_coverage(draft.files):
            raise ValueError("工程已有 sensor_coverage，请直接编辑已有配置")
        if self.stop_sec is not None and self.stop_sec < self.start_sec:
            raise ValueError("覆盖率结束时间早于开始时间")
        entry = draft.read("scenario.txt")
        geometry = (
            f"zone {self.zone}"
            if self.zone
            else f"""center_latitude {self.center_latitude}
   center_longitude {self.center_longitude}
   length {self.length_km} km
   width {self.width_km} km"""
        )
        block = f"""sensor_coverage
   platform {self.platform}
   sensor {self.sensor}
   {geometry}
   sample_height {self.sample_height_m} m
   latitude_interval {self.latitude_interval_deg} deg
   longitude_interval {self.longitude_interval_deg} deg
   start_time {self.start_sec} sec
   update_interval {self.update_interval_sec} sec
"""
        if self.stop_sec is not None:
            block += f"   stop_time {self.stop_sec} sec\n"
        return draft.write("scenario.txt", entry + "\n" + block + "end_sensor_coverage\n")


class CoverageReport(Input):
    status: Literal["succeeded"]
    platform: str
    sensor: str
    zone: str | None = None
    sample_count: int = Field(ge=1, le=1_000_000)
    grid_points: int = Field(ge=4, le=2_000_000)
    start_time_sec: float = Field(ge=0)
    stop_time_sec: float = Field(ge=0)
    last_sample_time_sec: float = Field(ge=0)
    update_interval_sec: float = Field(gt=0)
    instantaneous_coverage: float = Field(ge=0, le=1)
    cumulative_coverage: float = Field(ge=0, le=1)
    time_average_coverage: float = Field(ge=0, le=1)
    first_coverage_time_sec: float

    @model_validator(mode="after")
    def check_samples(self):
        last = self.start_time_sec + (self.sample_count - 1) * self.update_interval_sec
        if not math.isclose(last, self.last_sample_time_sec, rel_tol=0, abs_tol=1e-8) or not (
            last - 1e-9 <= self.stop_time_sec < last + self.update_interval_sec
        ):
            raise ValueError("覆盖率采样时间不完整")
        if self.instantaneous_coverage > self.cumulative_coverage + 1e-12:
            raise ValueError("当前覆盖率超过累计覆盖率")
        if self.first_coverage_time_sec != -1 and not (
            self.start_time_sec <= self.first_coverage_time_sec <= self.last_sample_time_sec
        ):
            raise ValueError("首次覆盖时间超出采样窗口")
        return self


def read_coverage(folder):
    report = folder / "coverage.json"
    samples = folder / "coverage.csv"
    for path in (report, samples):
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"缺少有效的 {path.name}，请检查 C100217 插件及运行日志")
    if report.stat().st_size > 65536:
        raise ValueError("coverage.json 过大")
    try:
        result = CoverageReport.model_validate_json(report.read_bytes())
    except ValueError as exc:
        raise ValueError("coverage.json 未通过校验，请检查 sensor_coverage 运行日志") from exc
    with samples.open("rb") as stream:
        expected = (
            b"time_sec,instantaneous_coverage,cumulative_coverage,time_average_coverage,first_coverage_time_sec"
        )
        if stream.readline(256).strip() != expected:
            raise ValueError("coverage.csv 表头不匹配")
        for _ in range(result.sample_count):
            row = stream.readline(256)
            if not row.endswith(b"\n") or row.count(b",") != 4:
                raise ValueError("coverage.csv 采样行不完整")
        if stream.read(1):
            raise ValueError("coverage.csv 与汇总采样数不一致")
        last = (
            result.last_sample_time_sec,
            result.instantaneous_coverage,
            result.cumulative_coverage,
            result.time_average_coverage,
            result.first_coverage_time_sec,
        )
        if any(not math.isclose(float(cell), value, abs_tol=1e-12) for cell, value in zip(row.split(b","), last)):
            raise ValueError("coverage.csv 末次采样与汇总不一致")
    return result.model_dump(exclude_none=True)


class CoverageAdapter(ModuleAdapter):
    """Audited Level 3 adapter for C100217 sensor_coverage plugin."""

    module_id = "c100217.sensor_coverage"

    def input_schema(self):
        return CoverageRequest.model_json_schema()

    def detect(self, files):
        return requests_coverage(files)

    def validate_project(self, files, scene):
        count = count_coverage_blocks(files)
        if count > 1:
            return f"工程包含 {count} 个 sensor_coverage 配置块，C100217 仅支持一个"
        return None

    def parse_result(self, folder, relative, files=None):
        return {
            "summaryKey": "coverage",
            "data": read_coverage(folder),
            "recordFields": {
                "coveragePath": relative + "/coverage.json",
                "coverageCsvPath": relative + "/coverage.csv",
            },
        }


register_adapter(CoverageAdapter())
